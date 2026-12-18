# -*- coding: utf-8 -*-
"""SaaS subscriptions + billing periods (provider control database).

Design notes — the money rules this module lives by:

* Prices are PARAMETERS (``esy_saas_billing.price_<package code>``),
  never constants. They ship empty because the owner has not decided
  them. A period whose package has no price produces NO invoice and
  a visible "price not set" event on the subscription; the run does
  not advance past it silently.
* A period is one row with a UNIQUE (subscription, period_key) key,
  created before any invoice exists. Invoicing a period twice is
  therefore structurally impossible, not just unlikely: the row is
  the claim check, the invoice hangs off it, and the run also takes
  a ``FOR UPDATE NOWAIT`` row lock on the subscription so two runs
  never process the same subscription concurrently.
* Payments live in core accounting. The run RE-DERIVES each
  period's state from its invoice's ``payment_state`` on every
  pass — "paid" is a cached observation, never a terminal state:
  a payment that is unreconciled, reversed or cancelled flips the
  period back to invoiced, ``paid_through`` is recomputed as the
  longest CONTIGUOUS paid run from the first period, and the
  escalation re-engages. ``in_payment`` counts as settled: Odoo
  sets it only once a payment is posted against the invoice, and
  the re-derivation catches its reversal the same way.
* Tenant enforcement rides the EXISTING agent contract: this module
  writes only ``esy_saas.expiry_date`` (plus clearing
  ``esy_saas.warn_stage``) into the tenant over the manager's
  XML-RPC channel — the exact parameters esy_saas_agent's ladder
  honours. It never writes ``esy_saas.state``, so a manual suspend
  from the panel always wins over billing. The tenant's expiry is
  READ BACK and re-pushed whenever it drifts (the panel's Renew
  writes the same parameter): billing owns the expiry of a
  subscribed tenant, verified — never assumed.
"""
import logging
import math
from datetime import timedelta

import psycopg2
from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

PERIOD_DELTAS = {
    "monthly": relativedelta(months=1),
    "annual": relativedelta(years=1),
}

SUBSCRIPTION_STATES = [
    ("draft", "Draft"),
    ("active", "Active"),
    ("overdue", "Overdue"),
    ("escalated", "Escalated (tenant expiry pulled back)"),
    ("cancelled", "Cancelled"),
]

LIVE_STATES = ("draft", "active", "overdue", "escalated")


class EsySaasSubscription(models.Model):
    _name = "esy.saas.subscription"
    _description = "OdooESY SaaS Subscription"
    _inherit = ["mail.thread"]
    _order = "tenant_id, id"

    name = fields.Char(
        string="Subscription", compute="_compute_name", store=True)
    tenant_id = fields.Many2one(
        "esy.saas.tenant", string="Tenant", required=True,
        ondelete="restrict", tracking=True)
    partner_id = fields.Many2one(
        "res.partner", string="Billing contact",
        help="The tenant's contact on the PROVIDER's books: period "
             "invoices are issued to this partner. Auto-created at "
             "activation, stamped ref=saas:<subdomain> so it is "
             "always found again — and never confused with another "
             "tenant's or customer's partner.")
    package_id = fields.Many2one(
        "esy.saas.package", string="Package", required=True,
        ondelete="restrict", tracking=True,
        help="The package this subscription bills. Its code selects "
             "the price parameter (esy_saas_billing.price_<code>).")
    company_id = fields.Many2one(
        "res.company", string="Provider company", required=True,
        default=lambda self: self.env.company,
        help="The provider company the period invoices are issued "
             "from (the control database's own company).")
    period_type = fields.Selection(
        [("monthly", "Monthly"), ("annual", "Annual")],
        required=True, default="monthly", tracking=True)
    start_date = fields.Date(
        required=True, default=fields.Date.context_today,
        tracking=True,
        help="Start of the first billing period.")
    state = fields.Selection(
        SUBSCRIPTION_STATES, default="draft", required=True,
        tracking=True)
    paid_through = fields.Date(
        string="Paid through", readonly=True,
        help="Last covered day of the latest fully paid period. "
             "Empty means no period has been paid yet.")
    period_ids = fields.One2many(
        "esy.saas.subscription.period", "subscription_id",
        string="Billing periods")
    next_due_date = fields.Date(
        string="Next due", compute="_compute_schedule", store=True,
        help="Start of the next period that still needs an invoice "
             "(or of the period currently blocked on a missing "
             "price).")
    current_period_label = fields.Char(
        string="Current period", compute="_compute_schedule",
        store=True)
    last_invoice_id = fields.Many2one(
        "account.move", string="Last invoice",
        compute="_compute_schedule", store=True)
    last_invoice_state = fields.Selection(
        [("paid", "Paid"), ("unpaid", "Unpaid"), ("none", "—")],
        string="Last invoice payment", compute="_compute_schedule",
        store=True)
    synced_expiry = fields.Date(
        string="Expiry synced to tenant", readonly=True,
        help="The esy_saas.expiry_date value last VERIFIED in the "
             "tenant database by the billing sync (read back on "
             "every run, re-pushed whenever it drifts).")
    sync_error = fields.Text(
        string="Last tenant-sync error", readonly=True,
        help="Non-empty means the tenant could not be reached at "
             "the last sync; the run retries on its next pass.")
    escalated_date = fields.Date(
        string="Escalated on", readonly=True)

    # ------------------------------------------------------------------
    @api.depends("tenant_id", "package_id", "period_type")
    def _compute_name(self):
        for sub in self:
            label = dict(sub._fields["period_type"].selection).get(
                sub.period_type, sub.period_type or "")
            sub.name = _("%(t)s — %(p)s (%(per)s)") % {
                "t": sub.tenant_id.name or "—",
                "p": sub.package_id.name or "—",
                "per": label,
            }

    @api.depends("period_ids.date_start", "period_ids.date_end",
                 "period_ids.invoice_id",
                 "period_ids.invoice_id.payment_state",
                 "period_ids.state", "start_date", "period_type")
    def _compute_schedule(self):
        for sub in self:
            periods = sub.period_ids.sorted("date_start")
            invoiced = [p for p in periods if p.invoice_id]
            if invoiced:
                last = invoiced[-1]
                sub.last_invoice_id = last.invoice_id
                sub.last_invoice_state = (
                    "paid" if last.state == "paid" else "unpaid")
            else:
                sub.last_invoice_id = False
                sub.last_invoice_state = "none"
            pending = [p for p in periods if p.state == "pending"]
            if pending:
                sub.next_due_date = pending[0].date_start
            elif periods:
                sub.next_due_date = periods[-1].date_end
            else:
                sub.next_due_date = sub.start_date
            if periods:
                current = periods[-1]
                sub.current_period_label = "%s → %s" % (
                    current.date_start,
                    current.date_end - timedelta(days=1))
            else:
                sub.current_period_label = "—"

    @api.model_create_multi
    def create(self, vals_list):
        # Pre-insert check so the common path raises the friendly
        # ValidationError; the partial unique index installed by
        # the post-init hook is the concurrent backstop.
        for vals in vals_list:
            if vals.get("state", "draft") == "cancelled":
                continue
            tenant_id = vals.get("tenant_id")
            if not tenant_id:
                continue
            other = self.search([
                ("tenant_id", "=", tenant_id),
                ("state", "!=", "cancelled"),
            ], limit=1)
            if other:
                raise ValidationError(_(
                    "Tenant %(t)s already has a live subscription "
                    "(%(s)s). Cancel it before creating another.",
                    t=other.tenant_id.name, s=other.name))
        return super().create(vals_list)

    @api.constrains("tenant_id", "state")
    def _check_one_live_subscription(self):
        for sub in self:
            if sub.state == "cancelled":
                continue
            other = self.search([
                ("tenant_id", "=", sub.tenant_id.id),
                ("state", "!=", "cancelled"),
                ("id", "!=", sub.id),
            ], limit=1)
            if other:
                raise ValidationError(_(
                    "Tenant %(t)s already has a live subscription "
                    "(%(s)s). Cancel it before creating another.",
                    t=sub.tenant_id.name, s=other.name))

    _SCHEDULE_FIELDS = (
        "tenant_id", "package_id", "period_type", "start_date",
        "company_id")

    def write(self, vals):
        # The schedule inputs define the period claim keys; once
        # periods exist they are frozen — changing them would
        # corrupt the claim arithmetic and could re-point billing
        # at another tenant. Cancel and recreate instead.
        touched = set(self._SCHEDULE_FIELDS) & set(vals)
        if touched:
            for sub in self:
                if sub.period_ids:
                    raise UserError(_(
                        "The %(f)s of subscription %(s)s cannot "
                        "be changed once billing periods exist — "
                        "the period schedule is built on them. "
                        "Cancel this subscription and create a new "
                        "one instead.",
                        f=", ".join(sorted(touched)), s=sub.name))
        return super().write(vals)

    def unlink(self):
        # Deleting a subscription erases the claim history while
        # its invoices survive in accounting. Cancel is the
        # designed off-ramp; only untouched drafts may be deleted.
        for sub in self:
            if sub.period_ids.filtered("invoice_id"):
                raise UserError(_(
                    "Subscription %(s)s has invoiced periods and "
                    "cannot be deleted — cancel it instead, so the "
                    "billing history stays auditable.", s=sub.name))
        return super().unlink()

    # ------------------------------------------------------------------
    # Parameters
    # ------------------------------------------------------------------
    def _price_params(self):
        """(price, currency) for this subscription's package.

        Price <= 0 / unparsable / non-finite / missing all mean
        UNSET — the owner has not decided prices, and an unset
        price must never turn into an invoice. A configured
        currency code that does not exist is a provider
        configuration error (UserError, surfaced as a blocked
        period), never a silent re-denomination."""
        self.ensure_one()
        ICP = self.env["ir.config_parameter"].sudo()
        raw = ICP.get_param(
            "esy_saas_billing.price_%s" % self.package_id.code, "")
        try:
            price = float(raw or 0)
        except (TypeError, ValueError):
            price = 0.0
        if not math.isfinite(price) or price <= 0:
            return 0.0, self.company_id.currency_id
        currency = self.company_id.currency_id
        code = (ICP.get_param("esy_saas_billing.currency", "")
                or "").strip()
        if code:
            # The parameter is explicit operator intent: honour it
            # even when the currency record is archived in this
            # database (most non-company currencies ship inactive).
            found = self.env["res.currency"].with_context(
                active_test=False).search(
                    [("name", "=", code)], limit=1)
            if not found:
                raise UserError(_(
                    "The billing currency parameter "
                    "esy_saas_billing.currency is set to '%(c)s', "
                    "which is not a known currency. Fix the "
                    "parameter (or clear it to use the company "
                    "currency).", c=code))
            currency = found
        return price, currency

    def _grace_days(self):
        ICP = self.env["ir.config_parameter"].sudo()
        try:
            return max(0, int(
                ICP.get_param("esy_saas_billing.grace_days", "7")
                or 7))
        except (TypeError, ValueError):
            return 7

    # ------------------------------------------------------------------
    # Partner
    # ------------------------------------------------------------------
    def _ensure_partner(self):
        """The tenant's billing contact on the provider side.

        Identity rule (money code — never guess): a partner belongs
        to a tenant only via the provider's explicit choice on the
        subscription, or via the ``saas:<subdomain>`` stamp in the
        partner's ``ref`` that THIS code writes when it creates the
        partner. Name/email matches are never reused — tenant names
        are not unique and the provider's address book holds other
        customers; invoicing the wrong legal entity is worse than
        one extra partner record."""
        self.ensure_one()
        if self.partner_id:
            return self.partner_id
        tenant = self.tenant_id
        Partner = self.env["res.partner"].sudo()
        stamp = "saas:%s" % (tenant.subdomain or tenant.db_name)
        partner = Partner.search([("ref", "=", stamp)], limit=1)
        if not partner:
            partner = Partner.create({
                "name": tenant.name,
                "email": tenant.admin_email or False,
                "ref": stamp,
                "is_company": True,
                "customer_rank": 1,
                "comment": _(
                    "SaaS billing contact for tenant %s "
                    "(created by esy_saas_billing).")
                % tenant.subdomain,
            })
        self.partner_id = partner
        return partner

    # ------------------------------------------------------------------
    # Period helpers
    # ------------------------------------------------------------------
    def _period_end(self, start):
        return start + PERIOD_DELTAS[self.period_type]

    def _next_period_start(self):
        self.ensure_one()
        periods = self.period_ids.sorted("date_start")
        if periods:
            return periods[-1].date_end
        return self.start_date

    def _create_period(self, start):
        """Create the period row claiming [start, end).

        The UNIQUE(subscription_id, period_key) constraint is the
        structural idempotency guarantee: if a concurrent run
        already claimed this period, return its row instead of
        creating a second one."""
        self.ensure_one()
        Period = self.env["esy.saas.subscription.period"]
        key = start.isoformat()
        try:
            with self.env.cr.savepoint():
                period = Period.create({
                    "subscription_id": self.id,
                    "period_key": key,
                    "date_start": start,
                    "date_end": self._period_end(start),
                    "due_date": start,
                })
                self.invalidate_recordset(["period_ids"])
                return period
        except psycopg2.IntegrityError:
            existing = Period.search([
                ("subscription_id", "=", self.id),
                ("period_key", "=", key)], limit=1)
            if existing:
                return existing
            raise

    def _oldest_unpaid_past_grace(self, today):
        """The earliest invoiced period whose invoice is still not
        fully paid and whose due date + billing grace has passed —
        the escalation trigger (and the generation brake)."""
        self.ensure_one()
        grace = self._grace_days()
        for period in self.period_ids.sorted("date_start"):
            if period.state != "invoiced" or not period.invoice_id:
                continue
            if period.invoice_id.payment_state in ("paid",
                                                   "in_payment"):
                continue
            if today > period.due_date + timedelta(days=grace):
                return period
        return False

    def _set_period_blocked(self, period, reason_key, message,
                            failed=True):
        """Record WHY a period cannot be invoiced right now, exactly
        once per distinct reason: a chatter event on the
        subscription + a billing operation on the tenant."""
        self.ensure_one()
        if period.blocked_reason == reason_key:
            return
        period.blocked_reason = reason_key
        self.message_post(body=message)
        self.tenant_id._log_op("billing", message, failed=failed)

    # ------------------------------------------------------------------
    # Invoicing
    # ------------------------------------------------------------------
    def _create_invoice(self, period, price, currency):
        """Draft customer invoice on the provider's own company."""
        self.ensure_one()
        company = self.company_id
        Journal = self.env["account.journal"].sudo()
        journal = Journal.search([
            ("type", "=", "sale"),
            ("company_id", "=", company.id),
            ("active", "=", True),
        ], limit=1, order="id")
        if not journal:
            raise UserError(_(
                "No sales journal exists for company %(c)s — "
                "configure the provider company's accounting first.",
                c=company.name))
        account = self.env["account.account"].sudo().search([
            ("account_type", "in", ("income", "income_other")),
            ("company_ids", "in", company.id),
            ("active", "=", True),
        ], limit=1)
        if not account:
            raise UserError(_(
                "No income account exists for company %(c)s — "
                "configure the provider company's chart of accounts "
                "first.", c=company.name))
        partner = self._ensure_partner()
        label = _(
            "OdooESY subscription — %(pkg)s (%(per)s), "
            "%(start)s to %(end)s") % {
                "pkg": self.package_id.name,
                "per": dict(
                    self._fields["period_type"].selection
                )[self.period_type],
                "start": period.date_start,
                "end": period.date_end - timedelta(days=1),
            }
        move = self.env["account.move"].sudo().create({
            "move_type": "out_invoice",
            "partner_id": partner.id,
            "company_id": company.id,
            "journal_id": journal.id,
            "currency_id": currency.id,
            "invoice_date": period.date_start,
            "invoice_date_due": period.due_date,
            "invoice_origin": _("SaaS subscription %s") % self.name,
            "invoice_line_ids": [(0, 0, {
                "name": label,
                "quantity": 1.0,
                "price_unit": price,
                "account_id": account.id,
            })],
        })
        return move

    def _try_invoice_period(self, period):
        """Invoice one pending period. Returns True when the period
        left the pending state with an invoice; False (with the
        reason recorded once) when it must wait."""
        self.ensure_one()
        try:
            price, currency = self._price_params()
        except UserError as exc:
            # Provider configuration error (e.g. an unknown
            # currency code): block the period visibly instead of
            # invoicing in a silently wrong currency.
            self._set_period_blocked(
                period, "config:%s" % exc,
                _("Billing: invoice for %(t)s, period %(start)s "
                  "could not be created: %(e)s",
                  t=self.tenant_id.name, start=period.date_start,
                  e=exc))
            return False
        if price <= 0:
            self._set_period_blocked(
                period, "no_price",
                _("Billing: NO INVOICE created for %(t)s, period "
                  "%(start)s → %(end)s — the price for package "
                  "'%(pkg)s' is not set (parameter "
                  "esy_saas_billing.price_%(code)s is empty). Set "
                  "the price and re-run billing; nothing was "
                  "advanced or charged.",
                  t=self.tenant_id.name, start=period.date_start,
                  end=period.date_end - timedelta(days=1),
                  pkg=self.package_id.name,
                  code=self.package_id.code))
            return False
        try:
            invoice = self._create_invoice(period, price, currency)
        except UserError as exc:
            self._set_period_blocked(
                period, "config:%s" % exc,
                _("Billing: invoice for %(t)s, period %(start)s "
                  "could not be created: %(e)s",
                  t=self.tenant_id.name, start=period.date_start,
                  e=exc))
            return False
        period.write({
            "invoice_id": invoice.id,
            "amount": price,
            "currency_id": currency.id,
            "state": "invoiced",
            "blocked_reason": False,
        })
        self.message_post(body=_(
            "Billing: draft invoice %(inv)s created for period "
            "%(start)s → %(end)s — %(amount)s %(cur)s.",
            inv=invoice.name or invoice.id, start=period.date_start,
            end=period.date_end - timedelta(days=1),
            amount=price, cur=currency.name))
        self.tenant_id._log_op(
            "billing",
            _("Invoice %(inv)s created for period %(start)s "
              "(%(amount)s %(cur)s).",
              inv=invoice.name or invoice.id,
              start=period.date_start, amount=price,
              cur=currency.name))
        return True

    # ------------------------------------------------------------------
    # The billing run
    # ------------------------------------------------------------------
    def _refresh_period_payments(self):
        """Re-derive period states from the invoices themselves.

        Runs over ALL invoiced/paid periods on every pass — "paid"
        is a cached observation, not a terminal state: a payment
        that is unreconciled, reversed or cancelled flips the
        period back to invoiced, and a cancelled invoice frees its
        period back to pending (re-invoiced with a fresh draft).
        Partial payments deliberately advance nothing. Afterwards
        paid_through is recomputed as the last day of the longest
        CONTIGUOUS paid run starting at the first period, so paying
        a later invoice can never mask an earlier unpaid one."""
        self.ensure_one()
        for period in self.period_ids:
            if period.state not in ("invoiced", "paid"):
                continue
            if not period.invoice_id:
                # The invoice was DELETED (draft moves can be):
                # the claim is orphaned — free the period like the
                # cancelled case, or it would stay "invoiced"
                # forever, never re-billed and never escalated.
                period.write({
                    "amount": 0.0,
                    "currency_id": False,
                    "state": "pending",
                    "blocked_reason": False,
                })
                self.message_post(body=_(
                    "Billing: the invoice for period %(start)s no "
                    "longer exists (deleted); the period returned "
                    "to pending and will be re-invoiced.",
                    start=period.date_start))
                continue
            invoice = period.invoice_id
            if invoice.state == "cancel":
                period.write({
                    "invoice_id": False,
                    "amount": 0.0,
                    "currency_id": False,
                    "state": "pending",
                    "blocked_reason": False,
                })
                self.message_post(body=_(
                    "Billing: the invoice for period %(start)s was "
                    "cancelled by the provider; the period returned "
                    "to pending and will be re-invoiced on the next "
                    "run.", start=period.date_start))
                continue
            settled = invoice.payment_state in ("paid", "in_payment")
            if settled and period.state != "paid":
                period.state = "paid"
            elif not settled and period.state != "invoiced":
                self.message_post(body=_(
                    "Billing: the payment covering period %(start)s "
                    "no longer settles invoice %(inv)s (payment "
                    "state: %(ps)s); the period is unpaid again.",
                    start=period.date_start,
                    inv=invoice.name or invoice.id,
                    ps=invoice.payment_state))
                period.state = "invoiced"
        paid_through = False
        for period in self.period_ids.sorted(
                key=lambda p: (p.date_start, p.id)):
            if period.state != "paid":
                break
            paid_through = period.date_end - timedelta(days=1)
        if self.paid_through != paid_through:
            self.paid_through = paid_through

    def _generate_due_periods(self, today):
        self.ensure_one()
        created = 0
        while True:
            pending = self.period_ids.filtered(
                lambda p: p.state == "pending"
            ).sorted("date_start")[:1]
            if pending:
                if pending.invoice_id:
                    # Defensive repair: a pending period that
                    # already carries an invoice must never be
                    # invoiced twice — reclassify it and let the
                    # payment refresh judge it.
                    pending.state = "invoiced"
                    continue
                if self._oldest_unpaid_past_grace(today):
                    # The brake applies to pending periods too:
                    # never pile another receivable onto a tenant
                    # already escalated for non-payment.
                    return
                if not self._try_invoice_period(pending):
                    return
                continue
            next_start = self._next_period_start()
            if next_start > today:
                return
            if self._oldest_unpaid_past_grace(today):
                # Never pile new invoices onto a tenant who is
                # already escalated for non-payment.
                return
            if created >= 12:
                # Catch-up cap: a subscription activated with a
                # start date far in the past generates at most 12
                # periods per run; the next run continues, so a
                # cron timeout can never roll back all progress.
                _logger.info(
                    "esy_saas_billing: subscription %s hit the "
                    "per-run catch-up cap (12 periods)", self.id)
                return
            period = self._create_period(next_start)
            created += 1
            if period.state == "pending" and not period.invoice_id:
                if not self._try_invoice_period(period):
                    return

    def _desired_expiry(self, today):
        """(state, expiry) the subscription wants right now.

        Good standing: the tenant's expiry sits at the end of the
        latest BILLED period, so the agent's ladder warns and
        renews around the real billing cycle. Escalated (an invoice
        unpaid past the billing grace): the expiry is pulled back
        to the paid-through date, and the agent's own grace/block
        ladder takes it from there. Before the first invoice exists
        the expiry is left alone entirely (None)."""
        self.ensure_one()
        past_grace = self._oldest_unpaid_past_grace(today)
        if past_grace:
            expiry = self.paid_through or (
                self.start_date - timedelta(days=1))
            return "escalated", expiry
        periods = self.period_ids.sorted("date_start")
        billed = [p for p in periods
                  if p.state in ("invoiced", "paid")]
        if not billed:
            # No invoice exists yet (typically: the price is not
            # set). Billing does not manage the tenant's expiry
            # until money machinery is actually engaged — the
            # provisioning / panel expiry stays in charge.
            return "active", None
        expiry = billed[-1].date_end - timedelta(days=1)
        unpaid = any(p.state == "invoiced" for p in billed)
        return ("overdue" if unpaid else "active"), expiry

    def _sync_tenant_expiry(self, desired):
        """Make the tenant's expiry equal ``desired``, verified by
        READ-BACK over the manager's XML-RPC channel on every run.

        Billing is not the only writer of the tenant's expiry — the
        panel's Renew action writes it too — so a cached "already
        synced" value can never be trusted: the tenant's actual
        parameter is read, and re-pushed whenever it differs. (For
        a billing-managed tenant a manual Renew is therefore
        overridden by the next billing run; renew by registering
        the payment, or cancel the subscription first.) Failure is
        recorded, never fatal: local books stay correct and the
        next run retries."""
        self.ensure_one()
        tenant = self.tenant_id
        try:
            proxy, uid = tenant._rpc()
            params = tenant._rpc_get_params(proxy, uid)
            current = params.get("esy_saas.expiry_date")
            pushed = False
            if current != desired.isoformat() \
                    or params.get("esy_saas.warn_stage"):
                # Push BOTH whenever either drifted: the two
                # set_param calls are separate RPCs, so a failure
                # between them must not be masked by the read-back
                # of the one that succeeded.
                tenant._rpc_set_params(proxy, uid, {
                    "esy_saas.expiry_date": desired.isoformat(),
                    "esy_saas.warn_stage": "",
                })
                pushed = True
        except Exception as exc:  # noqa: BLE001 - unreachable tenant
            # must not corrupt the provider's own books.
            self.sync_error = str(exc)
            tenant._log_op(
                "billing",
                _("Billing sync FAILED (expiry %(e)s not pushed "
                  "to the tenant): %(err)s", e=desired, err=exc),
                failed=True)
            return False
        self.write({
            "synced_expiry": desired,
            "sync_error": False,
        })
        if tenant.expiry_date != desired:
            tenant.write({"expiry_date": desired})
        if pushed:
            tenant._log_op(
                "billing",
                _("Billing sync: tenant expiry set to %s.") % desired)
        return True

    def _update_escalation(self, today):
        self.ensure_one()
        state, expiry = self._desired_expiry(today)
        vals = {}
        if state != self.state:
            vals["state"] = state
            if state == "escalated":
                vals["escalated_date"] = today
                self.message_post(body=_(
                    "Billing: ESCALATED — an invoice is unpaid past "
                    "the %(g)s-day grace. The tenant's expiry is "
                    "pulled back to %(e)s; the tenant agent's "
                    "read-only grace / block ladder now applies. "
                    "Register the payment and re-run billing to "
                    "restore.", g=self._grace_days(), e=expiry))
            elif self.state == "escalated":
                vals["escalated_date"] = False
                self.message_post(body=_(
                    "Billing: escalation cleared — expiry restored "
                    "to %(e)s.", e=expiry))
        if vals:
            self.write(vals)
        if expiry is not None:
            self._sync_tenant_expiry(expiry)

    def _billing_run_one(self):
        """One full pass over this subscription. Returns False when
        another run already holds the subscription's row lock."""
        self.ensure_one()
        if self.state in ("draft", "cancelled"):
            return False
        try:
            with self.env.cr.savepoint():
                self.env.cr.execute(
                    "SELECT id FROM esy_saas_subscription "
                    "WHERE id = %s FOR UPDATE NOWAIT", [self.id])
        except psycopg2.OperationalError:
            _logger.info(
                "esy_saas_billing: subscription %s is locked by "
                "another run — skipped", self.id)
            return False
        today = fields.Date.context_today(self)
        self._refresh_period_payments()
        self._generate_due_periods(today)
        self._refresh_period_payments()
        self._update_escalation(today)
        return True

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_activate(self):
        for sub in self:
            if sub.state != "draft":
                raise UserError(_(
                    "Only a draft subscription can be activated."))
            sub._ensure_partner()
            sub.state = "active"
            sub.tenant_id._log_op(
                "billing",
                _("Subscription activated: %(pkg)s, %(per)s, "
                  "from %(start)s.",
                  pkg=sub.package_id.name, per=sub.period_type,
                  start=sub.start_date))
            sub._billing_run_one()
        return True

    def action_run_billing(self):
        for sub in self:
            sub._billing_run_one()
        return True

    def action_cancel(self):
        for sub in self:
            if sub.state == "cancelled":
                continue
            sub.state = "cancelled"
            sub.tenant_id._log_op(
                "billing",
                _("Subscription cancelled. Billing no longer "
                  "manages this tenant's expiry — manage it from "
                  "the tenant form (Renew / Suspend)."))
        return True

    def action_open_last_invoice(self):
        self.ensure_one()
        if not self.last_invoice_id:
            raise UserError(_("No invoice has been created yet."))
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "view_mode": "form",
            "res_id": self.last_invoice_id.id,
        }

    # ------------------------------------------------------------------
    @api.model
    def _cron_billing_run(self):
        """Daily pass over every live subscription. One tenant's
        failure (unreachable database, bad configuration) is logged
        and never aborts the pass for the others."""
        subs = self.search(
            [("state", "in", ("active", "overdue", "escalated"))])
        for sub in subs:
            try:
                with self.env.cr.savepoint():
                    sub._billing_run_one()
            except Exception as exc:  # noqa: BLE001 - per-tenant
                # isolation. The savepoint rolled this subscription
                # back; record the failure on it OUTSIDE the
                # savepoint so the operator can see it in the panel
                # (best effort — the log line always remains).
                _logger.exception(
                    "esy_saas_billing: run failed for subscription "
                    "%s (tenant %s)", sub.id, sub.tenant_id.name)
                try:
                    with self.env.cr.savepoint():
                        sub.sync_error = _(
                            "Billing run failed: %s") % exc
                except Exception:  # noqa: BLE001
                    _logger.exception(
                        "esy_saas_billing: could not record the "
                        "run failure on subscription %s", sub.id)


class EsySaasSubscriptionPeriod(models.Model):
    _name = "esy.saas.subscription.period"
    _description = "OdooESY SaaS Billing Period"
    _order = "subscription_id, date_start"

    subscription_id = fields.Many2one(
        "esy.saas.subscription", string="Subscription", required=True,
        ondelete="cascade", index=True)
    tenant_id = fields.Many2one(
        "esy.saas.tenant", string="Tenant",
        related="subscription_id.tenant_id", store=True, index=True)
    period_key = fields.Char(
        required=True,
        help="Unique claim key of this period inside its "
             "subscription (the period start, ISO format). The "
             "database constraint on (subscription, period_key) is "
             "what makes double-invoicing a period impossible.")
    date_start = fields.Date(required=True)
    date_end = fields.Date(
        required=True,
        help="Exclusive end: the period covers [date_start, "
             "date_end).")
    due_date = fields.Date(
        required=True,
        help="The period's invoice is due on this date (billing in "
             "advance: the period start).")
    state = fields.Selection([
        ("pending", "Pending (no invoice)"),
        ("invoiced", "Invoiced"),
        ("paid", "Paid"),
        ("cancelled", "Cancelled"),
    ], default="pending", required=True)
    invoice_id = fields.Many2one(
        "account.move", string="Invoice", ondelete="set null")
    invoice_payment_state = fields.Selection(
        related="invoice_id.payment_state",
        string="Invoice payment")
    invoice_total = fields.Monetary(
        related="invoice_id.amount_total", string="Invoice total")
    amount = fields.Float(
        string="Billed amount",
        help="Snapshot of the price parameter used for this "
             "period's invoice (0 while no invoice exists).")
    currency_id = fields.Many2one("res.currency", string="Currency")
    blocked_reason = fields.Char(
        string="Blocked reason", readonly=True,
        help="Why this period has no invoice yet (a missing price "
             "or a provider accounting configuration gap). The "
             "matching event is posted on the subscription exactly "
             "once per distinct reason.")

    _period_key_unique = models.Constraint(
        "UNIQUE(subscription_id, period_key)",
        "A subscription can only claim each billing period once.")

    @api.depends("subscription_id", "date_start", "date_end")
    def _compute_display_name(self):
        for period in self:
            period.display_name = "%s · %s → %s" % (
                period.subscription_id.tenant_id.name or "",
                period.date_start,
                period.date_end - timedelta(days=1)
                if period.date_end else "",
            )

# -*- coding: utf-8 -*-
"""Billing money-rules, proven without a live tenant server.

The tenant XML-RPC channel is faked at the manager's own seam
(``esy.saas.tenant._rpc`` / ``_rpc_set_params``): the tests capture
exactly which parameters billing would push into a tenant database.
The live provider+tenant proof lives in the gate scripts.
"""
from datetime import date, timedelta
from unittest import mock

import psycopg2

from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase


class FakeTenantRPC:
    """Captures the params billing pushes into the tenant, and
    serves them back on read-back (the sync verifies by reading).
    ``fail`` simulates an unreachable tenant database."""

    def __init__(self):
        self.params = {}
        self.calls = 0
        self.fail = False

    def _check(self):
        if self.fail:
            raise Exception("tenant unreachable (fake)")

    def rpc(self, tenant):
        self.calls += 1
        self._check()
        return (object(), 1)

    def get_params(self, tenant, proxy, uid):
        self._check()
        return dict(self.params)

    def set_params(self, tenant, proxy, uid, mapping):
        self._check()
        self.params.update(mapping)


class TestSaasBilling(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Subscription = cls.env["esy.saas.subscription"]
        cls.Period = cls.env["esy.saas.subscription.period"]
        cls.Tenant = cls.env["esy.saas.tenant"]
        cls.Package = cls.env["esy.saas.package"]
        cls.ICP = cls.env["ir.config_parameter"].sudo()
        cls.basic = cls.Package.search(
            [("code", "=", "basic")], limit=1)
        company = cls.env.company
        Account = cls.env["account.account"]

        def get_account(code, name, atype):
            found = Account.search(
                [("code", "=", code),
                 ("company_ids", "in", company.id)], limit=1)
            return found or Account.create({
                "name": name, "code": code, "account_type": atype,
                "company_ids": [(6, 0, [company.id])],
            })

        # A generic chart may already exist in the test database —
        # reuse by code, create only what is missing.
        cls.income = get_account(
            "410000", "SaaS subscription income", "income")
        cls.receivable = get_account(
            "121100", "SaaS receivable", "asset_receivable")
        Journal = cls.env["account.journal"]

        def get_journal(code, name, jtype):
            found = Journal.search(
                [("code", "=", code),
                 ("company_id", "=", company.id)], limit=1)
            return found or Journal.create({
                "name": name, "code": code, "type": jtype,
                "company_id": company.id,
            })

        cls.sale_journal = get_journal("SAAS", "SaaS Sales", "sale")
        cls.bank_journal = get_journal("SBNK", "SaaS Bank", "bank")
        # Payments need an outstanding account: Odoo 19 resolves it
        # from the chart template or the company transfer account.
        if not company.transfer_account_id:
            liquidity = get_account(
                "101000", "SaaS bank liquidity", "asset_cash")
            company.transfer_account_id = liquidity
        cls.today = date.today()

    def setUp(self):
        super().setUp()
        self.fake = FakeTenantRPC()
        tenant_model = type(self.env["esy.saas.tenant"])
        patcher_rpc = mock.patch.object(
            tenant_model, "_rpc", lambda t: self.fake.rpc(t))
        patcher_get = mock.patch.object(
            tenant_model, "_rpc_get_params",
            lambda t, proxy, uid: self.fake.get_params(t, proxy, uid))
        patcher_set = mock.patch.object(
            tenant_model, "_rpc_set_params",
            lambda t, proxy, uid, mapping:
                self.fake.set_params(t, proxy, uid, mapping))
        patcher_rpc.start()
        patcher_get.start()
        patcher_set.start()
        self.addCleanup(patcher_rpc.stop)
        self.addCleanup(patcher_get.stop)
        self.addCleanup(patcher_set.stop)
        self.ICP.set_param("esy_saas_billing.grace_days", "7")

    # ------------------------------------------------------------------
    def _tenant(self, subdomain="billco"):
        return self.Tenant.create({
            "name": "Billing Co %s" % subdomain,
            "subdomain": subdomain,
            "package_id": self.basic.id,
            "start_as": "active",
            "admin_email": "%s@example.com" % subdomain,
            "provider_password": "fake-provider-pw",
        })

    def _subscription(self, tenant, start, period_type="monthly"):
        return self.Subscription.create({
            "tenant_id": tenant.id,
            "package_id": self.basic.id,
            "period_type": period_type,
            "start_date": start,
        })

    def _set_price(self, value, code="basic"):
        self.ICP.set_param(
            "esy_saas_billing.price_%s" % code,
            "" if value is None else str(value))

    def _pay(self, invoice, amount=None):
        invoice.action_post()
        ctx = {"active_model": "account.move",
               "active_ids": invoice.ids}
        vals = {"journal_id": self.bank_journal.id}
        if amount is not None:
            vals["amount"] = amount
        wizard = self.env["account.payment.register"].with_context(
            ctx).create(vals)
        wizard.action_create_payments()
        invoice.invalidate_recordset(["payment_state"])
        return invoice

    # ------------------------------------------------------------------
    def test_price_unset_no_invoice_event_once(self):
        self._set_price(None)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        periods = sub.period_ids
        self.assertEqual(len(periods), 1)
        self.assertEqual(periods.state, "pending")
        self.assertFalse(periods.invoice_id)
        events = sub.message_ids.filtered(
            lambda m: "is not set" in (m.body or "")
            or "غير مضبوط" in (m.body or ""))
        self.assertEqual(len(events), 1)
        # A second run changes nothing: no new period, no invoice,
        # no duplicate event, and the tenant expiry is untouched
        # (billing does not manage expiry before the first invoice).
        sub.action_run_billing()
        self.assertEqual(len(sub.period_ids), 1)
        self.assertFalse(sub.period_ids.invoice_id)
        events = sub.message_ids.filtered(
            lambda m: "is not set" in (m.body or "")
            or "غير مضبوط" in (m.body or ""))
        self.assertEqual(len(events), 1)
        self.assertNotIn("esy_saas.expiry_date", self.fake.params)
        # Setting the price later invoices the SAME pending period.
        self._set_price(100)
        sub.action_run_billing()
        self.assertEqual(len(sub.period_ids), 1)
        self.assertEqual(sub.period_ids.state, "invoiced")
        self.assertEqual(
            sub.period_ids.invoice_id.amount_total, 100.0)

    def test_invoice_once_idempotent(self):
        self._set_price(250)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        period = sub.period_ids
        self.assertEqual(period.state, "invoiced")
        invoice = period.invoice_id
        self.assertTrue(invoice)
        self.assertEqual(invoice.state, "draft")
        self.assertEqual(invoice.amount_total, 250.0)
        self.assertEqual(invoice.partner_id.email,
                         "billco@example.com")
        self.assertEqual(invoice.move_type, "out_invoice")
        # Repeated runs + repeated direct generation: still one.
        sub.action_run_billing()
        sub._billing_run_one()
        sub.action_run_billing()
        self.assertEqual(len(sub.period_ids), 1)
        moves = self.env["account.move"].search(
            [("partner_id", "=", sub.partner_id.id),
             ("move_type", "=", "out_invoice")])
        self.assertEqual(len(moves), 1)
        # Good standing: the tenant expiry was pushed to the end of
        # the billed period (last covered day).
        expected = period.date_end - timedelta(days=1)
        self.assertEqual(self.fake.params.get("esy_saas.expiry_date"),
                         expected.isoformat())
        self.assertEqual(sub.synced_expiry, expected)
        self.assertEqual(sub.state, "overdue")  # invoiced, unpaid

    def test_period_key_unique_structural(self):
        tenant = self._tenant()
        sub = self._subscription(tenant, self.today)
        first = sub._create_period(self.today)
        # A second claim of the same period returns the same row.
        second = sub._create_period(self.today)
        self.assertEqual(first.id, second.id)
        # And a raw duplicate insert is refused by the database.
        with self.assertRaises(psycopg2.IntegrityError):
            with self.env.cr.savepoint():
                self.Period.create({
                    "subscription_id": sub.id,
                    "period_key": self.today.isoformat(),
                    "date_start": self.today,
                    "date_end": self.today + timedelta(days=30),
                    "due_date": self.today,
                })

    def test_payment_advances_and_restores(self):
        self._set_price(100)
        tenant = self._tenant()
        start = self.today - timedelta(days=20)
        sub = self._subscription(tenant, start)
        sub.action_activate()
        # Due 20 days ago, grace 7: already escalated at activation.
        self.assertEqual(sub.state, "escalated")
        self.assertEqual(
            self.fake.params.get("esy_saas.expiry_date"),
            (start - timedelta(days=1)).isoformat())
        invoice = sub.period_ids.invoice_id
        self._pay(invoice)
        self.assertEqual(invoice.payment_state, "paid")
        sub.action_run_billing()
        period = sub.period_ids
        self.assertEqual(period.state, "paid")
        covered = period.date_end - timedelta(days=1)
        self.assertEqual(sub.paid_through, covered)
        self.assertEqual(sub.state, "active")
        self.assertEqual(self.fake.params.get("esy_saas.expiry_date"),
                         covered.isoformat())
        self.assertFalse(sub.escalated_date)

    def test_unpaid_past_grace_escalates(self):
        self._set_price(100)
        tenant = self._tenant()
        start = self.today - timedelta(days=20)
        sub = self._subscription(tenant, start)
        sub.action_activate()
        self.assertEqual(sub.state, "escalated")
        self.assertTrue(sub.escalated_date)
        # Tenant-side expiry = paid-through fallback (nothing paid:
        # the day before the subscription started).
        self.assertEqual(sub.synced_expiry,
                         start - timedelta(days=1))
        # Within grace there is NO escalation.
        tenant2 = self._tenant("withgrace")
        sub2 = self._subscription(
            tenant2, self.today - timedelta(days=3))
        sub2.action_activate()
        self.assertEqual(sub2.state, "overdue")
        self.assertNotEqual(
            sub2.synced_expiry,
            sub2.start_date - timedelta(days=1))

    def test_partial_payment_does_not_advance(self):
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        invoice = sub.period_ids.invoice_id
        self._pay(invoice, amount=40)
        self.assertEqual(invoice.payment_state, "partial")
        sub.action_run_billing()
        self.assertEqual(sub.period_ids.state, "invoiced")
        self.assertFalse(sub.paid_through)

    def test_cancelled_invoice_reinvoiced(self):
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        invoice = sub.period_ids.invoice_id
        invoice.button_cancel()
        sub.action_run_billing()
        period = sub.period_ids
        self.assertEqual(period.state, "invoiced")
        self.assertTrue(period.invoice_id)
        self.assertNotEqual(period.invoice_id.id, invoice.id)
        self.assertEqual(period.invoice_id.state, "draft")

    def test_one_live_subscription_per_tenant(self):
        tenant = self._tenant()
        self._subscription(tenant, self.today)
        with self.assertRaises(ValidationError):
            self._subscription(tenant, self.today)
        # After cancelling, a new one is allowed.
        tenant.subscription_ids.action_cancel()
        sub2 = self._subscription(tenant, self.today)
        self.assertTrue(sub2)

    def test_period_math(self):
        tenant = self._tenant()
        sub = self._subscription(tenant, date(2026, 1, 31))
        self.assertEqual(sub._period_end(date(2026, 1, 31)),
                         date(2026, 2, 28))
        tenant2 = self._tenant("annualco")
        annual = self._subscription(
            tenant2, date(2026, 1, 15), period_type="annual")
        self.assertEqual(annual._period_end(date(2026, 1, 15)),
                         date(2027, 1, 15))

    def test_currency_parameter(self):
        self._set_price(75)
        company_currency = self.env.company.currency_id.name
        other = "EUR" if company_currency != "EUR" else "USD"
        self.ICP.set_param("esy_saas_billing.currency", other)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        invoice = sub.period_ids.invoice_id
        self.assertEqual(invoice.currency_id.name, other)
        self.assertEqual(invoice.amount_total, 75.0)

    # ------------------------------------------------------------------
    # Review round: reversal, drift, failure, multi-period, guards
    # ------------------------------------------------------------------
    def test_never_writes_tenant_state_param(self):
        # Claim: billing rides ONLY the expiry parameter; the
        # agent's esy_saas.state is never written by billing, so a
        # manual suspend always wins.
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=20))
        sub.action_activate()
        self._pay(sub.period_ids.invoice_id)
        sub.action_run_billing()
        self.assertNotIn("esy_saas.state", self.fake.params)
        self.assertLessEqual(
            set(self.fake.params),
            {"esy_saas.expiry_date", "esy_saas.warn_stage"})

    def test_payment_reversal_reescalates(self):
        self._set_price(100)
        tenant = self._tenant()
        start = self.today - timedelta(days=20)
        sub = self._subscription(tenant, start)
        sub.action_activate()
        invoice = sub.period_ids.invoice_id
        self._pay(invoice)
        sub.action_run_billing()
        self.assertEqual(sub.state, "active")
        self.assertTrue(sub.paid_through)
        # The provider unreconciles the payment (bounced cheque):
        # the invoice is unpaid again, and the NEXT run must see
        # it — "paid" is an observation, not a terminal state.
        receivable_lines = invoice.line_ids.filtered(
            lambda line: line.account_id.account_type
            == "asset_receivable")
        receivable_lines.remove_move_reconcile()
        invoice.invalidate_recordset(["payment_state"])
        self.assertEqual(invoice.payment_state, "not_paid")
        sub.action_run_billing()
        self.assertEqual(sub.period_ids.state, "invoiced")
        self.assertFalse(sub.paid_through)
        self.assertEqual(sub.state, "escalated")
        self.assertEqual(
            self.fake.params.get("esy_saas.expiry_date"),
            (start - timedelta(days=1)).isoformat())

    def test_sync_failure_recorded_and_retried(self):
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        self.fake.fail = True
        sub.action_activate()
        # Local books are correct even though the tenant is down.
        self.assertEqual(sub.period_ids.state, "invoiced")
        self.assertTrue(sub.sync_error)
        self.assertNotIn("esy_saas.expiry_date", self.fake.params)
        self.fake.fail = False
        sub.action_run_billing()
        self.assertFalse(sub.sync_error)
        period = sub.period_ids
        self.assertEqual(
            self.fake.params.get("esy_saas.expiry_date"),
            (period.date_end - timedelta(days=1)).isoformat())

    def test_tenant_side_drift_is_repushed(self):
        # The panel's Renew writes the tenant expiry directly;
        # billing owns a subscribed tenant's expiry and must heal
        # any drift on the next run (verified by read-back).
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        desired = self.fake.params.get("esy_saas.expiry_date")
        self.assertTrue(desired)
        self.fake.params["esy_saas.expiry_date"] = "2031-05-05"
        sub.action_run_billing()
        self.assertEqual(
            self.fake.params.get("esy_saas.expiry_date"), desired)

    def test_multi_period_lifecycle(self):
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=70))
        sub.action_activate()
        # Only period 1 exists: the brake stops invoice pile-up
        # while it is unpaid past grace, and the tenant escalates.
        self.assertEqual(len(sub.period_ids), 1)
        self.assertEqual(sub.state, "escalated")
        p1 = sub.period_ids[0]
        self._pay(p1.invoice_id)
        sub.action_run_billing()
        self.assertEqual(len(sub.period_ids), 2)
        p2 = sub.period_ids.sorted("date_start")[1]
        self.assertEqual(p2.state, "invoiced")
        # Still escalated (p2 unpaid past grace), expiry pulled
        # back to the end of the PAID period 1 — not start-1.
        self.assertEqual(sub.state, "escalated")
        self.assertEqual(sub.synced_expiry,
                         p1.date_end - timedelta(days=1))
        self._pay(p2.invoice_id)
        sub.action_run_billing()
        self.assertEqual(len(sub.period_ids), 3)
        p3 = sub.period_ids.sorted("date_start")[2]
        self.assertEqual(p3.state, "invoiced")
        self.assertEqual(sub.synced_expiry,
                         p2.date_end - timedelta(days=1))
        self._pay(p3.invoice_id)
        sub.action_run_billing()
        self.assertEqual(sub.state, "active")
        self.assertEqual(sub.paid_through,
                         p3.date_end - timedelta(days=1))
        self.assertEqual(sub.synced_expiry,
                         p3.date_end - timedelta(days=1))

    def test_garbage_price_is_unset(self):
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        for garbage in ("nan", "inf", "1e999", "abc", "-5"):
            self._set_price(garbage)
            if sub.state == "draft":
                sub.action_activate()
            else:
                sub.action_run_billing()
            self.assertEqual(sub.period_ids.state, "pending",
                             "price %r must not invoice" % garbage)
            self.assertFalse(sub.period_ids.invoice_id)
        self._set_price(100)
        sub.action_run_billing()
        self.assertEqual(sub.period_ids.state, "invoiced")

    def test_unknown_currency_blocks_period(self):
        self._set_price(100)
        self.ICP.set_param("esy_saas_billing.currency", "QQQ")
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        period = sub.period_ids
        self.assertEqual(period.state, "pending")
        self.assertFalse(period.invoice_id)
        self.assertTrue(
            (period.blocked_reason or "").startswith("config:"))

    def test_grace_boundary(self):
        self._set_price(100)
        # due + grace == today: NOT past grace yet.
        tenant_a = self._tenant("edgeok")
        sub_a = self._subscription(
            tenant_a, self.today - timedelta(days=7))
        sub_a.action_activate()
        self.assertEqual(sub_a.state, "overdue")
        # due + grace < today: past grace, escalated.
        tenant_b = self._tenant("edgepast")
        sub_b = self._subscription(
            tenant_b, self.today - timedelta(days=8))
        sub_b.action_activate()
        self.assertEqual(sub_b.state, "escalated")

    def test_partner_isolation_same_name(self):
        # Two DIFFERENT tenants sharing one display name must never
        # share a billing partner (money goes to legal entities,
        # not to name matches).
        self._set_price(100)
        t1 = self.Tenant.create({
            "name": "Same Name Co",
            "subdomain": "sameone",
            "package_id": self.basic.id,
            "start_as": "active",
            "admin_email": "one@example.com",
            "provider_password": "fake-provider-pw",
        })
        t2 = self.Tenant.create({
            "name": "Same Name Co",
            "subdomain": "sametwo",
            "package_id": self.basic.id,
            "start_as": "active",
            "admin_email": "two@example.com",
            "provider_password": "fake-provider-pw",
        })
        s1 = self._subscription(t1, self.today - timedelta(days=3))
        s2 = self._subscription(t2, self.today - timedelta(days=3))
        s1.action_activate()
        s2.action_activate()
        self.assertNotEqual(s1.partner_id.id, s2.partner_id.id)
        self.assertEqual(s1.partner_id.ref, "saas:sameone")
        self.assertEqual(s2.partner_id.ref, "saas:sametwo")
        self.assertEqual(
            s1.period_ids.invoice_id.partner_id.id, s1.partner_id.id)
        self.assertEqual(
            s2.period_ids.invoice_id.partner_id.id, s2.partner_id.id)

    def test_deleted_invoice_frees_period(self):
        # Deleting a draft invoice (instead of cancelling it) must
        # not strand the period: the next run frees it to pending
        # and re-invoices it.
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        invoice = sub.period_ids.invoice_id
        invoice.unlink()
        sub.action_run_billing()
        period = sub.period_ids
        self.assertEqual(period.state, "invoiced")
        self.assertTrue(period.invoice_id)
        self.assertNotEqual(period.invoice_id.id, invoice.id)

    def test_tenant_billing_summary(self):
        self._set_price(100)
        tenant = self._tenant()
        sub = self._subscription(
            tenant, self.today - timedelta(days=3))
        sub.action_activate()
        tenant.invalidate_recordset(
            ["billing_state", "billing_summary"])
        self.assertEqual(tenant.billing_state, "overdue")
        self.assertIn("Next due", tenant.billing_summary)
        self.assertIn(sub.name, tenant.billing_summary)

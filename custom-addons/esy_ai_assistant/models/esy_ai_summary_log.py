# -*- coding: utf-8 -*-
"""Daily manager summary over WhatsApp (19.0.2.0.0).

Once a day a cron job composes ONE Arabic WhatsApp message per
company from the assistant's own data tools (services/ai_tools.py —
the same figures the chat assistant answers with, never a second
computation path) and queues it through flousflow_whatsapp's
outbound outbox to ONE explicitly configured manager number.

Safety discipline (the feature ships DISABLED and with NO recipient):

* The recipient is the ``esy_ai_assistant.daily_summary_number``
  system parameter and nothing else. No number is ever harvested
  from partners, users or the connected line itself, and it must
  look like a full international number (10-15 digits) before
  anything is queued.
* With the toggle off, an empty/invalid number, or no connected
  WhatsApp number, the job sends NOTHING and writes a ``skipped``
  (or ``failed`` for a malformed number) log row.
* Idempotency: a ``sent`` log row for (day, company) blocks any
  re-send, and the queued message carries a per-day
  ``client_idempotency_key`` whose UNIQUE constraint in
  flousflow_whatsapp makes a duplicate queue record impossible.
  ``esy_ai_assistant.daily_summary_last_sent`` mirrors the last
  sent date for quick inspection only; the log is the authority.
* A ``sent`` row means "accepted into flousflow's outbox" — the
  linked WhatsApp message carries the live delivery state
  (queued/sending/sent/delivered/read/failed, with flousflow's own
  retries). If that message ends ``failed``, a manual re-run the
  same day queues a fresh copy instead of trusting the dead one.
* Every outcome — sent, skipped, failed — leaves a row in this log;
  the recipient is stored masked only.
"""
import logging
import math
import re
from datetime import datetime, time, timedelta

from odoo import api, fields, models
from odoo.addons.flousflow_whatsapp.models.number import normalize_phone

from ..services.ai_tools import EsyAiTools

_logger = logging.getLogger(__name__)

PARAM_ENABLED = "esy_ai_assistant.daily_summary_enabled"
PARAM_NUMBER = "esy_ai_assistant.daily_summary_number"
PARAM_HOUR = "esy_ai_assistant.daily_summary_hour"
PARAM_LAST_SENT = "esy_ai_assistant.daily_summary_last_sent"

_WEEKDAYS_AR = (
    "الاثنين",
    "الثلاثاء",
    "الأربعاء",
    "الخميس",
    "الجمعة",
    "السبت",
    "الأحد",
)


def _param_bool(raw):
    return str(raw or "").strip().lower() in ("true", "1", "yes")


def _mask_phone(phone):
    """'+967*****3456' — country code + last 4, never the subscriber."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) <= 7:
        return "****"
    return "+" + digits[:3] + "*" * (len(digits) - 7) + digits[-4:]


def _valid_international(phone):
    """E.164 shape: '+' followed by 10-15 digits, first one non-zero.

    The 10-digit floor deliberately rejects a bare local number
    (a 9-digit Yemeni mobile without its 967 country code would be
    queued to a different country's subscriber)."""
    if not phone:
        return False
    digits = phone[1:] if phone.startswith("+") else ""
    return digits.isdigit() and 10 <= len(digits) <= 15 and digits[0] != "0"


class EsyAiSummaryLog(models.Model):
    _name = "esy.ai.summary.log"
    _description = "ESY AI Daily WhatsApp Summary Log"
    _order = "run_date desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    run_date = fields.Date(
        string="Run Date",
        required=True,
        default=lambda self: fields.Date.today(),
        index=True,
    )
    company_id = fields.Many2one(
        "res.company", string="Company", ondelete="cascade", index=True
    )
    state = fields.Selection(
        [
            ("sent", "Sent (queued)"),
            ("skipped", "Skipped"),
            ("failed", "Failed"),
        ],
        required=True,
        default="skipped",
        index=True,
    )
    recipient_masked = fields.Char(string="Recipient (masked)")
    body = fields.Text(string="Message")
    whatsapp_message_id = fields.Many2one(
        "flousflow.whatsapp.message",
        string="WhatsApp Message",
        ondelete="set null",
    )
    whatsapp_conversation_id = fields.Many2one(
        "flousflow.whatsapp.conversation",
        string="WhatsApp Conversation",
        ondelete="set null",
    )
    note = fields.Char(string="Note")
    error = fields.Text(string="Error")

    @api.depends("run_date", "state")
    def _compute_name(self):
        for log in self:
            log.name = "Daily summary %s (%s)" % (
                log.run_date or "",
                log.state or "",
            )

    # ------------------------------------------------------------------
    # Composition — every figure comes from EsyAiTools, verbatim.
    # ------------------------------------------------------------------
    @api.model
    def _format_amount(self, value, currency):
        places = currency.decimal_places if currency else 2
        return "{:,.{dp}f}".format(float(value or 0.0), dp=places)

    @api.model
    def compose_daily_summary(self, company):
        """Return (body, figures) for ``company`` using the AI tools.

        The env's active company drives the tools, so callers bind the
        env with ``with_company`` first. The message is Arabic by
        design (the manager reads Arabic); a section with no data
        states that fact in one line instead of disappearing.
        """
        env = self.env
        tools = EsyAiTools(env)
        # Same day basis the tools themselves use (fields.Date.today),
        # so the header date can never disagree with the figures.
        today = fields.Date.today()
        currency = company.currency_id
        cur_name = currency.name or ""
        fmt = lambda value: self._format_amount(value, currency)  # noqa: E731

        invoices_yesterday = tools.invoices_summary("yesterday")
        orders_today = tools.sales_summary("today")
        balances = tools.journal_balances()
        debts = tools.top_debts(5)
        stock = tools.low_stock(5)
        figures = {
            "invoices_yesterday": invoices_yesterday,
            "orders_today": orders_today,
            "journal_balances": balances,
            "top_debts": debts,
            "low_stock": stock,
        }

        lines = [
            "ملخص الأعمال اليومي",
            "%s %s — %s"
            % (
                _WEEKDAYS_AR[today.weekday()],
                today.isoformat(),
                company.name,
            ),
            "",
            "فواتير أمس: %s فاتورة بإجمالي %s %s"
            % (
                invoices_yesterday["invoices"],
                fmt(invoices_yesterday["total"]),
                cur_name,
            ),
            "غير المسدد منها: %s %s" % (fmt(invoices_yesterday["unpaid"]), cur_name),
            "طلبات اليوم المؤكدة: %s طلب بإجمالي %s %s"
            % (orders_today["orders"], fmt(orders_today["total"]), cur_name),
            "",
            "الأرصدة:",
        ]
        if balances["journals"]:
            for journal in balances["journals"]:
                lines.append(
                    "- %s: %s %s" % (journal["name"], fmt(journal["balance"]), cur_name)
                )
        else:
            lines.append("لا توجد دفاتر نقدية أو بنكية")
        lines.append("")
        lines.append("أكبر الأرصدة المستحقة على العملاء:")
        if debts["debts"]:
            for debt in debts["debts"]:
                lines.append("- %s: %s %s" % (debt["name"], fmt(debt["amount"]), cur_name))
            lines.append(
                "إجمالي الأرصدة المستحقة: %s %s" % (fmt(debts["total"]), cur_name)
            )
        else:
            lines.append("لا أرصدة مستحقة على العملاء")
        lines.append("")
        lines.append("تنبيهات المخزون المنخفض:")
        if stock["products"]:
            for product in stock["products"]:
                lines.append(
                    "- %s: المتبقي %s %s"
                    % (
                        product["name"],
                        fmt(product["on_hand"]),
                        product["uom"],
                    )
                )
        else:
            lines.append("لا تنبيهات مخزون منخفض")
        return "\n".join(lines), figures

    # ------------------------------------------------------------------
    # Sending — flousflow_whatsapp's own outbox, the automated path
    # campaigns/templates use: find-or-create the conversation on the
    # connected number (its primary team's context), then create the
    # queued outbound message. (message.queue_outbound is the
    # interactive inbox RPC: it demands the assigned agent and a
    # composer lock, so automation cannot — and must not — use it.)
    # ------------------------------------------------------------------
    @api.model
    def _summary_key(self, company, run_date, retry=0):
        key = "esy-ai-daily-summary-%s-%s" % (company.id, run_date.isoformat())
        return key if not retry else "%s-retry%s" % (key, retry)

    @api.model
    def _find_queued_message(self, company, key):
        return (
            self.env["flousflow.whatsapp.message"]
            .sudo()
            .search(
                [
                    ("company_id", "=", company.id),
                    ("client_idempotency_key", "=", key),
                ],
                limit=1,
            )
        )

    @api.model
    def _queue_summary_message(self, number, phone, body, company, run_date, retry=0):
        key = self._summary_key(company, run_date, retry)
        existing = self._find_queued_message(company, key)
        if existing:
            return existing, existing.conversation_id
        Conversation = self.env["flousflow.whatsapp.conversation"].sudo()
        conversation = Conversation.search(
            [
                ("number_id", "=", number.id),
                ("company_id", "=", company.id),
                ("customer_phone_normalized", "=", phone),
                ("state", "not in", ["closed", "spam", "blocked"]),
            ],
            order="id",
            limit=1,
        )
        if not conversation:
            conversation = Conversation.create(
                {
                    "number_id": number.id,
                    "team_id": number.primary_team_id.id,
                    "company_id": number.company_id.id,
                    "customer_phone_normalized": phone,
                    "state": "unassigned",
                }
            )
        message = self.env["flousflow.whatsapp.message"].sudo().create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "text",
                "body": body,
                "client_idempotency_key": key,
                "author_user_id": self.env.user.id,
                "state": "queued",
                "next_attempt_at": fields.Datetime.now(),
            }
        )
        conversation._notify_realtime("message", message)
        return message, conversation

    # ------------------------------------------------------------------
    # The cron entry point. Never raises: a WhatsApp outage must not
    # break the cron chain, and a failure leaves a trace, not a retry
    # storm (the job is daily; the next automatic run is tomorrow).
    # ------------------------------------------------------------------
    @api.model
    def run_scheduled_summary(self):
        params = self.env["ir.config_parameter"].sudo()
        run_date = fields.Date.today()
        try:
            enabled = _param_bool(params.get_param(PARAM_ENABLED))
            raw_number = (params.get_param(PARAM_NUMBER) or "").strip()
            if not enabled or not raw_number:
                self.create(
                    {
                        "run_date": run_date,
                        "state": "skipped",
                        "note": "غير مهيأ: %s"
                        % ("الميزة معطلة" if not enabled else "لم يُضبط رقم المدير"),
                    }
                )
                _logger.info(
                    "ESY AI daily summary: skipped — not configured (%s).",
                    "feature disabled" if not enabled else "no recipient configured",
                )
                return True

            phone = normalize_phone(raw_number)
            if not _valid_international(phone):
                self.create(
                    {
                        "run_date": run_date,
                        "state": "failed",
                        "recipient_masked": _mask_phone(raw_number),
                        "error": "Recipient %s is not a full international number."
                        % _mask_phone(raw_number),
                        "note": "رقم المدير المضبوط غير صالح — يجب أن يكون دوليًا كاملًا",
                    }
                )
                _logger.warning(
                    "ESY AI daily summary: configured recipient is not a full "
                    "international number; nothing sent."
                )
                return True

            numbers = (
                self.env["flousflow.whatsapp.number"]
                .sudo()
                .search([("state", "=", "connected")], order="company_id, id")
            )
            if not numbers:
                self.create(
                    {
                        "run_date": run_date,
                        "state": "skipped",
                        "note": "لا يوجد رقم واتساب متصل",
                    }
                )
                _logger.info(
                    "ESY AI daily summary: skipped — no connected WhatsApp number."
                )
                return True

            # One summary per company that owns a connected number
            # (first connected number of the company wins); companies
            # are independent — one failing never blocks the others.
            seen_companies = set()
            for number in numbers:
                company = number.company_id
                if company.id in seen_companies:
                    continue
                seen_companies.add(company.id)
                self._run_company_summary(
                    number, phone, company, run_date, raw_number
                )
            return True
        except Exception:  # noqa: BLE001 - the cron chain must survive anything
            _logger.exception("ESY AI daily summary: unexpected failure")
            return True

    @api.model
    def _run_company_summary(self, number, phone, company, run_date, raw_number):
        """Send (or trace) today's summary for one company."""
        sent_log = self.search(
            [
                ("run_date", "=", run_date),
                ("company_id", "=", company.id),
                ("state", "=", "sent"),
            ],
            limit=1,
        )
        if sent_log:
            message = sent_log.whatsapp_message_id
            if message and message.state != "failed":
                _logger.info(
                    "ESY AI daily summary: already sent for %s / company %s; "
                    "skipping.",
                    run_date,
                    company.id,
                )
                return
            # The queued copy died in flousflow: fall through and queue
            # a fresh one under a retry key, then refresh this log row.
        if not number.allow_outbound:
            self.create(
                {
                    "run_date": run_date,
                    "company_id": company.id,
                    "state": "skipped",
                    "note": "الإرسال الصادر معطّل على رقم الواتساب المتصل",
                }
            )
            _logger.info(
                "ESY AI daily summary: skipped — outbound disabled on number %s.",
                number.id,
            )
            return

        body = False
        try:
            # Compose AND queue inside one savepoint: if either hits a
            # database error, the rollback restores a usable
            # transaction so the failure trace below can still be
            # written (an aborted transaction would swallow it).
            with self.env.cr.savepoint():
                body, _figures = self.with_company(company).compose_daily_summary(
                    company
                )
                retry = 0
                if sent_log:
                    # Count previous attempts to pick the next retry key.
                    prefix = self._summary_key(company, run_date)
                    retry = (
                        self.env["flousflow.whatsapp.message"]
                        .sudo()
                        .search_count(
                            [
                                ("company_id", "=", company.id),
                                (
                                    "client_idempotency_key",
                                    "like",
                                    prefix + "%",
                                ),
                            ]
                        )
                    )
                message, conversation = self._queue_summary_message(
                    number, phone, body, company, run_date, retry=retry
                )
        except Exception as exc:  # noqa: BLE001 - trace, never crash the cron
            # A concurrent run may have won the idempotency race: its
            # message exists even though ours rolled back. That is a
            # success, not a failure — link it instead of crying wolf.
            winner = self._find_queued_message(
                company, self._summary_key(company, run_date)
            )
            if winner and not sent_log:
                self.create(
                    {
                        "run_date": run_date,
                        "company_id": company.id,
                        "state": "sent",
                        "recipient_masked": _mask_phone(raw_number),
                        "body": body or winner.body,
                        "whatsapp_message_id": winner.id,
                        "whatsapp_conversation_id": winner.conversation_id.id,
                        "note": "أُرسل عبر تشغيل متزامن",
                    }
                )
                return
            try:
                self.create(
                    {
                        "run_date": run_date,
                        "company_id": company.id,
                        "state": "failed",
                        "recipient_masked": _mask_phone(raw_number),
                        "body": body or False,
                        "error": str(exc)[:1000],
                        "note": "فشل إعداد الملخص أو إرساله",
                    }
                )
            except Exception:  # noqa: BLE001 - nothing more we can do
                _logger.exception(
                    "ESY AI daily summary: could not even record the failure"
                )
            _logger.exception(
                "ESY AI daily summary: send failed for %s / company %s",
                run_date,
                company.id,
            )
            return

        values = {
            "run_date": run_date,
            "company_id": company.id,
            "state": "sent",
            "recipient_masked": _mask_phone(raw_number),
            "body": body,
            "whatsapp_message_id": message.id,
            "whatsapp_conversation_id": conversation.id,
        }
        if sent_log:
            values["note"] = "أُعيد الإرسال بعد فشل نسخة سابقة في التسليم"
            sent_log.write(values)
        else:
            self.create(values)
        self.env["ir.config_parameter"].sudo().set_param(
            PARAM_LAST_SENT, run_date.isoformat()
        )
        _logger.info(
            "ESY AI daily summary: sent for %s / company %s (message %s).",
            run_date,
            company.id,
            message.id,
        )

    # ------------------------------------------------------------------
    # Settings support: place the cron's next call at the configured
    # hour (the CRON user's timezone), today if still ahead, else
    # tomorrow. Fully guarded: placing a cron must NEVER break a
    # settings save — any problem is logged and swallowed.
    # ------------------------------------------------------------------
    @api.model
    def reschedule_cron(self):
        try:
            cron = self.env.ref(
                "esy_ai_assistant.cron_daily_summary", raise_if_not_found=False
            )
            if not cron:
                return
            params = self.env["ir.config_parameter"].sudo()
            try:
                hour = float(params.get_param(PARAM_HOUR) or 7.0)
            except (TypeError, ValueError):
                hour = 7.0
            if not math.isfinite(hour):
                hour = 7.0
            hour = min(max(hour, 0.0), 23.99)
            import pytz

            tz_name = (cron.user_id.tz if cron.user_id else None) or "UTC"
            try:
                tz = pytz.timezone(tz_name)
            except Exception:  # noqa: BLE001 - bad tz name: fall back to UTC
                tz = pytz.UTC
            now_utc = datetime.now(pytz.UTC)
            local_date = now_utc.astimezone(tz).date()
            hh = int(hour)
            mm = int(round((hour - hh) * 60))
            if mm == 60:  # e.g. 7.999 rounds up to the next hour
                hh = (hh + 1) % 24
                mm = 0
                if hh == 0:
                    local_date += timedelta(days=1)
            naive = datetime.combine(local_date, time(hh, mm))
            candidate = tz.localize(naive, is_dst=False)
            if candidate <= now_utc:
                naive = datetime.combine(local_date + timedelta(days=1), time(hh, mm))
                candidate = tz.localize(naive, is_dst=False)
            nextcall = candidate.astimezone(pytz.UTC).replace(tzinfo=None)
            cron.sudo().write({"nextcall": fields.Datetime.to_string(nextcall)})
        except Exception:  # noqa: BLE001 - never break the caller's save
            _logger.exception("ESY AI daily summary: could not reschedule cron")

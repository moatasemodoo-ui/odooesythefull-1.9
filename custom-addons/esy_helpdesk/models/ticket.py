# -*- coding: utf-8 -*-
"""Helpdesk tickets ticketising WhatsApp conversations.

SLA deadlines are stored computes (editable afterwards so a manager
can renegotiate a deadline); breach flags are live computes so they
are always evaluated against *now* without a cron. CSAT uses the
existing WhatsApp path only: closing a ticket queues a plain text
message on its conversation (inside the 24-hour service window),
and :meth:`_handle_csat_reply` — called from the esy_helpdesk hook
on the connector's inbound handler — stores the customer's 1–5
reply. A manual wizard covers every other channel.
"""
import logging
import uuid
from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

DEFAULT_CSAT_MESSAGE = (
    "Thank you for contacting us! Your ticket %(ticket)s is now closed. "
    "How would you rate our service? Reply with a number from 1 (poor) "
    "to 5 (excellent)."
)


class EsyHelpdeskTicket(models.Model):
    _name = "esy.helpdesk.ticket"
    _description = "Helpdesk Ticket"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(
        string="Reference", readonly=True, copy=False, default="/"
    )
    subject = fields.Char(required=True, tracking=True)
    description = fields.Text()
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="cascade",
    )
    conversation_id = fields.Many2one(
        "flousflow.whatsapp.conversation",
        string="WhatsApp Conversation",
        check_company=True,
        index=True,
        ondelete="set null",
    )
    partner_id = fields.Many2one(
        "res.partner", string="Customer", index=True, ondelete="set null"
    )
    team_id = fields.Many2one(
        "flousflow.whatsapp.team",
        string="Team",
        check_company=True,
        index=True,
        ondelete="set null",
    )
    assigned_user_id = fields.Many2one(
        "res.users", string="Assignee", tracking=True, index=True
    )
    stage_id = fields.Many2one(
        "esy.helpdesk.stage",
        string="Stage",
        required=True,
        index=True,
        group_expand="_group_expand_stages",
        default=lambda self: self._default_stage(),
    )
    priority = fields.Selection(
        [
            ("0", "Normal"),
            ("1", "Important"),
            ("2", "Urgent"),
            ("3", "Critical"),
        ],
        default="0",
        required=True,
        tracking=True,
        index=True,
    )
    sla_policy_id = fields.Many2one(
        "esy.helpdesk.sla.policy",
        string="SLA Policy",
        default=lambda self: self._default_sla_policy(),
        ondelete="set null",
    )
    first_response_deadline = fields.Datetime(
        string="First Response Deadline",
        compute="_compute_sla_deadlines",
        store=True,
        readonly=False,
    )
    resolution_deadline = fields.Datetime(
        string="Resolution Deadline",
        compute="_compute_sla_deadlines",
        store=True,
        readonly=False,
    )
    first_response_at = fields.Datetime(
        string="First Response At", readonly=True, copy=False
    )
    closed_at = fields.Datetime(string="Closed At", readonly=True, copy=False)
    sla_first_response_breached = fields.Boolean(
        string="First Response Breached", compute="_compute_sla_breach"
    )
    sla_resolution_breached = fields.Boolean(
        string="Resolution Breached", compute="_compute_sla_breach"
    )
    sla_state = fields.Selection(
        [("ok", "On Track"), ("warning", "At Risk"), ("breached", "Breached")],
        string="SLA",
        compute="_compute_sla_breach",
    )
    # CSAT
    csat_state = fields.Selection(
        [
            ("not_sent", "Not Sent"),
            ("awaiting", "Awaiting Rating"),
            ("received", "Rating Received"),
        ],
        string="CSAT State",
        default="not_sent",
        readonly=True,
        copy=False,
    )
    csat_rating = fields.Integer(
        string="CSAT Rating (1-5)", readonly=True, copy=False
    )
    csat_comment = fields.Text(string="CSAT Comment", readonly=True, copy=False)
    csat_sent_at = fields.Datetime(string="CSAT Sent At", readonly=True, copy=False)

    # ------------------------------------------------------------------
    # Defaults / SLA computation
    # ------------------------------------------------------------------
    @api.model
    def _default_stage(self):
        return self.env["esy.helpdesk.stage"].search([], limit=1)

    @api.model
    def _default_sla_policy(self):
        return self.env["esy.helpdesk.sla.policy"].search(
            [
                "|",
                ("company_id", "=", self.env.company.id),
                ("company_id", "=", False),
            ],
            limit=1,
        )

    @api.model
    def _group_expand_stages(self, stages, domain):
        return self.env["esy.helpdesk.stage"].search([])

    @api.depends("sla_policy_id", "priority", "create_date")
    def _compute_sla_deadlines(self):
        for ticket in self:
            base = ticket.create_date or fields.Datetime.now()
            line = (
                ticket.sla_policy_id.line_for_priority(ticket.priority)
                if ticket.sla_policy_id
                else self.env["esy.helpdesk.sla.policy.line"]
            )
            ticket.first_response_deadline = (
                base + timedelta(hours=line.first_response_hours)
                if line and line.first_response_hours
                else False
            )
            ticket.resolution_deadline = (
                base + timedelta(hours=line.resolution_hours)
                if line and line.resolution_hours
                else False
            )

    def _compute_sla_breach(self):
        now = fields.Datetime.now()
        for ticket in self:
            closed = bool(ticket.stage_id.is_done)
            fr_breached = bool(
                ticket.first_response_deadline
                and (
                    ticket.first_response_at or now
                ) > ticket.first_response_deadline
            )
            effective_close = ticket.closed_at if closed else now
            res_breached = bool(
                ticket.resolution_deadline
                and effective_close
                and effective_close > ticket.resolution_deadline
            )
            ticket.sla_first_response_breached = fr_breached
            ticket.sla_resolution_breached = res_breached
            if fr_breached or res_breached:
                ticket.sla_state = "breached"
            elif not closed and (
                self._sla_at_risk(
                    ticket.first_response_deadline,
                    ticket.create_date,
                    now,
                    pending=not ticket.first_response_at,
                )
                or self._sla_at_risk(
                    ticket.resolution_deadline, ticket.create_date, now
                )
            ):
                ticket.sla_state = "warning"
            else:
                ticket.sla_state = "ok"

    @staticmethod
    def _sla_at_risk(deadline, start, now, pending=True):
        """At risk = inside the last quarter of the target window
        (proportional, so a 1-hour target warns at 15 minutes left
        rather than being 'at risk' from birth)."""
        if not deadline or not start or not pending:
            return False
        total = (deadline - start).total_seconds()
        remaining = (deadline - now).total_seconds()
        return 0 < remaining <= 0.25 * total

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("esy.helpdesk.ticket")
                    or "/"
                )
            conversation = (
                self.env["flousflow.whatsapp.conversation"].browse(
                    vals["conversation_id"]
                )
                if vals.get("conversation_id")
                else self.env["flousflow.whatsapp.conversation"]
            )
            if conversation:
                vals.setdefault("partner_id", conversation.partner_id.id or False)
                vals.setdefault("team_id", conversation.team_id.id or False)
                vals.setdefault(
                    "assigned_user_id", conversation.assigned_user_id.id or False
                )
                vals.setdefault("company_id", conversation.company_id.id)
                if conversation.first_response_at and not vals.get(
                    "first_response_at"
                ):
                    vals["first_response_at"] = conversation.first_response_at
        return super().create(vals_list)

    def write(self, vals):
        closing_now = set()
        if "stage_id" in vals:
            stage = self.env["esy.helpdesk.stage"].browse(vals["stage_id"])
            if stage.is_done:
                vals.setdefault("closed_at", fields.Datetime.now())
                closing_now = {t.id for t in self if not t.stage_id.is_done}
            else:
                vals.setdefault("closed_at", False)
        result = super().write(vals)
        if closing_now:
            for ticket in self.filtered(lambda t: t.id in closing_now):
                ticket._send_csat_request()
        return result

    def action_register_first_response(self):
        for ticket in self:
            if not ticket.first_response_at:
                ticket.first_response_at = fields.Datetime.now()
        return True

    # ------------------------------------------------------------------
    # CSAT
    # ------------------------------------------------------------------
    def _send_csat_request(self):
        """Queue the 1–5 rating request on the ticket's conversation
        through the existing WhatsApp outbox. Only inside Meta's
        24-hour service window; failures never block closing."""
        self.ensure_one()
        if self.csat_state != "not_sent" or not self.conversation_id:
            return False
        conversation = self.conversation_id
        try:
            if not conversation.is_within_service_window():
                _logger.info(
                    "CSAT for ticket %s skipped: conversation %s is outside "
                    "the 24-hour service window.",
                    self.id,
                    conversation.id,
                )
                return False
            template = (
                self.env["ir.config_parameter"]
                .sudo()
                .get_param("esy_helpdesk.csat_message", DEFAULT_CSAT_MESSAGE)
            )
            body = template % {"ticket": self.name}
            self.env["flousflow.whatsapp.message"].sudo().create(
                {
                    "conversation_id": conversation.id,
                    "direction": "outbound",
                    "source": "odoo",
                    "message_type": "text",
                    "body": body,
                    "client_idempotency_key": "csat-%s-%s"
                    % (self.id, uuid.uuid4().hex),
                    "state": "queued",
                    "next_attempt_at": fields.Datetime.now(),
                }
            )
            self.write(
                {"csat_state": "awaiting", "csat_sent_at": fields.Datetime.now()}
            )
            return True
        except Exception:  # noqa: BLE001 - CSAT must never break closing
            _logger.exception("CSAT request failed for ticket %s", self.id)
            return False

    def action_send_csat_request(self):
        for ticket in self:
            if ticket.csat_state == "received":
                raise UserError(_("A rating was already received for this ticket."))
            if ticket.csat_state == "awaiting":
                raise UserError(_("A rating request is already awaiting a reply."))
            if not ticket._send_csat_request():
                raise UserError(
                    _(
                        "The rating request could not be queued: the ticket "
                        "needs a WhatsApp conversation inside the 24-hour "
                        "service window."
                    )
                )
        return True

    @api.model
    def _handle_csat_reply(self, message):
        """Store a 1–5 rating arriving on a conversation that has a
        ticket awaiting CSAT. Called by the esy_helpdesk hook on the
        connector's inbound handler. Returns the ticket or empty."""
        body = (message.body or "").strip()
        if body not in ("1", "2", "3", "4", "5") or not message.conversation_id:
            return self.browse()
        ticket = self.search(
            [
                ("conversation_id", "=", message.conversation_id.id),
                ("csat_state", "=", "awaiting"),
            ],
            order="create_date desc, id desc",
            limit=1,
        )
        if ticket:
            ticket.write(
                {"csat_rating": int(body), "csat_state": "received"}
            )
            ticket.message_post(
                body=_("Customer rated this ticket %s/5 via WhatsApp.", body)
            )
        return ticket

    def action_open_csat_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Record Rating"),
            "res_model": "esy.helpdesk.csat.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_ticket_id": self.id},
        }

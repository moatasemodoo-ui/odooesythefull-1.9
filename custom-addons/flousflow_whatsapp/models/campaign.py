# -*- coding: utf-8 -*-
"""WhatsApp campaigns (Phase 3B).

A campaign sends ONE approved template to an audience segment
(partner domain and/or partner tags) through the module's existing
send path — :meth:`FlousflowWhatsappTemplate.send_to_conversation`,
which queues a ``flousflow.whatsapp.message`` in the connector
outbox. There is deliberately no second transport: the connector
claims, sends and reports statuses exactly as it does for inbox
messages, and the per-recipient delivery rows below simply mirror
the linked message's state.

Meta-policy guardrails, enforced in code:

- Only partners who explicitly opted in (``res.partner.whatsapp_opt_in``)
  are eligible. Everyone else in the segment is recorded as an
  *excluded* recipient with the reason — never silently dropped and
  never queued.
- Sending is rate-controlled: the cron wakes every minute and each
  campaign hands at most ``rate_per_minute`` new messages to the
  outbox per run.
"""
import logging

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools.safe_eval import safe_eval

from .number import normalize_phone

_logger = logging.getLogger(__name__)

_MESSAGE_STATE_MAP = {
    "queued": "queued",
    "sending": "queued",
    "sent": "sent",
    "delivered": "delivered",
    "read": "read",
    "failed": "failed",
}


class FlousflowWhatsappCampaign(models.Model):
    _name = "flousflow.whatsapp.campaign"
    _description = "FlousFlow WhatsApp Campaign"
    _inherit = ["mail.thread"]
    _order = "create_date desc, id desc"
    _check_company_auto = True

    name = fields.Char(required=True, tracking=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="cascade",
    )
    number_id = fields.Many2one(
        "flousflow.whatsapp.number",
        string="From Number",
        required=True,
        check_company=True,
        index=True,
        ondelete="restrict",
    )
    template_id = fields.Many2one(
        "flousflow.whatsapp.template",
        string="Approved Template",
        required=True,
        domain=[("status", "=", "APPROVED")],
        ondelete="restrict",
    )
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("scheduled", "Scheduled"),
            ("sending", "Sending"),
            ("done", "Done"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
        index=True,
    )
    scheduled_at = fields.Datetime(
        string="Send At",
        help="The campaign starts sending at this time (server time).",
    )
    rate_per_minute = fields.Integer(
        string="Messages per Minute",
        default=20,
        required=True,
        help="Rate control: at most this many new messages are handed "
        "to the outbox per minute.",
    )
    # Audience segment
    partner_domain = fields.Char(
        string="Partner Filter",
        default="[]",
        help="Domain on Contacts, e.g. [('customer_rank', '>', 0)]. "
        "Combined with the tags below.",
    )
    tag_ids = fields.Many2many(
        "res.partner.category", string="Partner Tags"
    )
    variable_ids = fields.One2many(
        "flousflow.whatsapp.campaign.variable",
        "campaign_id",
        string="Template Variables",
        help="Value source for each numbered template variable, as a "
        "field path on the contact (e.g. name, city, ref). Variable "
        "{{1}} defaults to the contact name when unmapped.",
    )
    recipient_ids = fields.One2many(
        "flousflow.whatsapp.campaign.recipient",
        "campaign_id",
        string="Recipients",
    )
    # Statistics (stored computes over recipient states)
    recipient_total = fields.Integer(
        string="Recipients", compute="_compute_stats", store=True
    )
    count_pending = fields.Integer(
        string="Pending", compute="_compute_stats", store=True
    )
    count_queued = fields.Integer(
        string="Queued", compute="_compute_stats", store=True
    )
    count_sent = fields.Integer(
        string="Sent", compute="_compute_stats", store=True
    )
    count_delivered = fields.Integer(
        string="Delivered", compute="_compute_stats", store=True
    )
    count_read = fields.Integer(
        string="Read", compute="_compute_stats", store=True
    )
    count_failed = fields.Integer(
        string="Failed", compute="_compute_stats", store=True
    )
    count_excluded = fields.Integer(
        string="Excluded", compute="_compute_stats", store=True
    )
    delivery_rate = fields.Float(
        string="Delivery Rate (%)", compute="_compute_stats", store=True
    )
    read_rate = fields.Float(
        string="Read Rate (%)", compute="_compute_stats", store=True
    )

    @api.depends(
        "recipient_ids.state",
        "recipient_ids.excluded",
        "recipient_ids.send_failed",
        "recipient_ids.message_id",
    )
    def _compute_stats(self):
        for campaign in self:
            states = campaign.recipient_ids.mapped("state")
            total = len(states)
            sent_like = sum(
                1 for s in states if s in ("sent", "delivered", "read")
            )
            delivered_like = sum(1 for s in states if s in ("delivered", "read"))
            failed = states.count("failed")
            denominator = sent_like + failed
            campaign.recipient_total = total
            campaign.count_pending = states.count("pending")
            campaign.count_queued = states.count("queued")
            campaign.count_sent = states.count("sent")
            campaign.count_delivered = states.count("delivered")
            campaign.count_read = states.count("read")
            campaign.count_failed = failed
            campaign.count_excluded = states.count("excluded")
            campaign.delivery_rate = (
                100.0 * delivered_like / denominator if denominator else 0.0
            )
            campaign.read_rate = (
                100.0 * states.count("read") / denominator if denominator else 0.0
            )

    # ------------------------------------------------------------------
    # Audience
    # ------------------------------------------------------------------
    def _audience_domain(self):
        self.ensure_one()
        domain = [("company_id", "in", [self.company_id.id, False])]
        custom = safe_eval(self.partner_domain or "[]")
        if not isinstance(custom, list):
            raise UserError(_("The partner filter must be a domain list."))
        domain += custom
        if self.tag_ids:
            domain.append(("category_id", "in", self.tag_ids.ids))
        return domain

    def action_build_audience(self):
        for campaign in self:
            if campaign.state not in ("draft", "scheduled"):
                raise UserError(
                    _("The audience can only be rebuilt while the campaign "
                      "is in Draft or Scheduled state.")
                )
            campaign.recipient_ids.unlink()
            partners = self.env["res.partner"].search(campaign._audience_domain())
            values = []
            excluded = 0
            for partner in partners:
                phone = partner.whatsapp_phone_normalized or normalize_phone(
                    partner.phone
                )
                reason = False
                if not partner.whatsapp_opt_in:
                    reason = _("No WhatsApp opt-in")
                elif not phone:
                    reason = _("No WhatsApp phone number")
                if reason:
                    excluded += 1
                values.append(
                    {
                        "campaign_id": campaign.id,
                        "partner_id": partner.id,
                        "phone": phone or False,
                        "excluded": bool(reason),
                        "exclusion_reason": reason,
                    }
                )
            if values:
                self.env["flousflow.whatsapp.campaign.recipient"].create(values)
            campaign.message_post(
                body=_(
                    "Audience built: %s contact(s), %s eligible, %s excluded "
                    "(opt-in / phone guardrails).",
                    len(values),
                    len(values) - excluded,
                    excluded,
                )
            )
        return True

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def action_schedule(self):
        for campaign in self:
            if campaign.state != "draft":
                raise UserError(_("Only a draft campaign can be scheduled."))
            if not campaign.recipient_ids:
                raise UserError(
                    _("Build the audience before scheduling the campaign.")
                )
            if not campaign.scheduled_at:
                campaign.scheduled_at = fields.Datetime.now()
            campaign.state = "scheduled"
        return True

    def action_cancel(self):
        for campaign in self:
            if campaign.state == "done":
                raise UserError(_("A finished campaign cannot be cancelled."))
            campaign.state = "cancelled"
        return True

    def action_reset_draft(self):
        for campaign in self:
            if campaign.state in ("sending",):
                raise UserError(
                    _("A campaign that is sending cannot return to draft.")
                )
            campaign.state = "draft"
        return True

    # ------------------------------------------------------------------
    # Sending (cron)
    # ------------------------------------------------------------------
    @api.model
    def cron_process_campaigns(self, now=None):
        now = now or fields.Datetime.now()
        campaigns = self.search(
            [
                ("state", "in", ["scheduled", "sending"]),
                ("scheduled_at", "<=", now),
            ],
            order="scheduled_at, id",
        )
        for campaign in campaigns:
            try:
                campaign._send_batch()
            except Exception:  # noqa: BLE001 - one campaign must not block others
                _logger.exception(
                    "WhatsApp campaign %s failed during batch send", campaign.id
                )
        return True

    def _send_batch(self):
        self.ensure_one()
        if self.state == "scheduled":
            self.state = "sending"
        allowance = max(1, self.rate_per_minute or 1)
        pending = self.recipient_ids.filtered(
            lambda r: r.state == "pending"
        )[:allowance]
        for recipient in pending:
            try:
                conversation = self._conversation_for_recipient(recipient)
                message = self.template_id.send_to_conversation(
                    conversation,
                    values=self._template_values(recipient.partner_id),
                )
                recipient.write(
                    {"message_id": message.id, "conversation_id": conversation.id}
                )
            except Exception as exc:  # noqa: BLE001 - record per-recipient
                _logger.warning(
                    "Campaign %s: send to partner %s failed: %s",
                    self.id,
                    recipient.partner_id.id,
                    exc,
                )
                recipient.write(
                    {"send_failed": True, "send_error": str(exc)[:500]}
                )
        remaining = self.recipient_ids.filtered(lambda r: r.state == "pending")
        if not remaining:
            self.state = "done"
            self.invalidate_recordset()
            self.message_post(
                body=_(
                    "Campaign finished: %s sent, %s delivered, %s read, "
                    "%s failed, %s excluded.",
                    self.count_sent + self.count_delivered + self.count_read,
                    self.count_delivered,
                    self.count_read,
                    self.count_failed,
                    self.count_excluded,
                )
            )

    def _conversation_for_recipient(self, recipient):
        """Find the partner's open conversation on the campaign number,
        or open one — the same pattern the connector uses for inbound
        messages, so campaign messages land in the shared inbox."""
        self.ensure_one()
        number = self.number_id
        phone = recipient.phone
        conversation_model = self.env["flousflow.whatsapp.conversation"].sudo()
        conversation = conversation_model.search(
            [
                ("number_id", "=", number.id),
                ("customer_phone_normalized", "=", phone),
                ("state", "not in", ["closed", "spam", "blocked"]),
            ],
            limit=1,
        )
        if not conversation:
            conversation = conversation_model.create(
                {
                    "number_id": number.id,
                    "team_id": number.primary_team_id.id,
                    "company_id": number.company_id.id,
                    "customer_phone_normalized": phone,
                    "partner_id": recipient.partner_id.id,
                    "state": "unassigned",
                }
            )
        return conversation

    def _template_values(self, partner):
        """Render values for the template's numbered variables from
        the campaign's field-path mapping on the contact."""
        self.ensure_one()
        numbers = self.template_id._variable_numbers()
        if not numbers:
            return []
        mapping = {
            line.variable_number: line.field_path for line in self.variable_ids
        }
        values = []
        for number in numbers:
            path = mapping.get(number)
            if not path:
                values.append((partner.name or "") if number == 1 else "")
                continue
            values.append(self._resolve_partner_value(partner, path))
        return values

    @staticmethod
    def _resolve_partner_value(partner, path):
        value = partner
        for part in (path or "").split("."):
            if not part or not getattr(value, "_name", False) or part not in value._fields:
                raise UserError(
                    _("The campaign variable path is invalid: %s") % path
                )
            value = value[part]
            if value is False or value is None or (
                getattr(value, "_name", False) and not value
            ):
                return ""
        if getattr(value, "_name", False):
            return ", ".join(value.mapped("display_name"))
        return str(value)


class FlousflowWhatsappCampaignVariable(models.Model):
    _name = "flousflow.whatsapp.campaign.variable"
    _description = "FlousFlow WhatsApp Campaign Variable"
    _order = "variable_number, id"

    campaign_id = fields.Many2one(
        "flousflow.whatsapp.campaign", required=True, ondelete="cascade"
    )
    variable_number = fields.Integer(string="Template Variable", required=True)
    field_path = fields.Char(
        string="Contact Field Path",
        required=True,
        help="For example: name, city, ref, parent_id.name.",
    )

    _variable_campaign_unique = models.Constraint(
        "unique(campaign_id, variable_number)",
        "Each template variable can only be mapped once per campaign.",
    )


class FlousflowWhatsappCampaignRecipient(models.Model):
    _name = "flousflow.whatsapp.campaign.recipient"
    _description = "FlousFlow WhatsApp Campaign Recipient"
    _order = "campaign_id, id"
    _check_company_auto = True

    campaign_id = fields.Many2one(
        "flousflow.whatsapp.campaign",
        required=True,
        ondelete="cascade",
        index=True,
    )
    company_id = fields.Many2one(
        related="campaign_id.company_id", store=True, index=True
    )
    partner_id = fields.Many2one(
        "res.partner", ondelete="set null", index=True
    )
    phone = fields.Char(string="WhatsApp Phone")
    excluded = fields.Boolean(readonly=True)
    exclusion_reason = fields.Char(readonly=True)
    send_failed = fields.Boolean(readonly=True)
    send_error = fields.Text(readonly=True)
    message_id = fields.Many2one(
        "flousflow.whatsapp.message", ondelete="set null", readonly=True
    )
    conversation_id = fields.Many2one(
        "flousflow.whatsapp.conversation", ondelete="set null", readonly=True
    )
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("queued", "Queued"),
            ("sent", "Sent"),
            ("delivered", "Delivered"),
            ("read", "Read"),
            ("failed", "Failed"),
            ("excluded", "Excluded"),
        ],
        compute="_compute_state",
        store=True,
        readonly=True,
        index=True,
    )

    _partner_campaign_unique = models.Constraint(
        "unique(campaign_id, partner_id)",
        "This contact is already a recipient of the campaign.",
    )

    @api.depends("excluded", "send_failed", "message_id.state")
    def _compute_state(self):
        for recipient in self:
            if recipient.excluded:
                recipient.state = "excluded"
            elif recipient.send_failed:
                recipient.state = "failed"
            elif not recipient.message_id:
                recipient.state = "pending"
            elif recipient.message_id.state == "failed":
                recipient.state = "failed"
            else:
                recipient.state = _MESSAGE_STATE_MAP.get(
                    recipient.message_id.state, "queued"
                )

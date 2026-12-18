from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from odoo.orm.identifiers import NewId


class FlousflowWhatsappPurgeWizard(models.TransientModel):
    _name = "flousflow.whatsapp.purge.wizard"
    _description = "Permanently Delete WhatsApp Conversation"

    conversation_ids = fields.Many2many(
        "flousflow.whatsapp.conversation",
        # Explicit short relation: the auto-generated name
        # (flousflow_whatsapp_conversation_flousflow_whatsapp_purge_wizard_rel)
        # exceeds PostgreSQL's 63-character identifier limit.
        relation="flousflow_wa_purge_conv_rel",
        column1="wizard_id",
        column2="conversation_id",
        string="Conversations",
        required=True,
    )
    summary = fields.Text(
        string="What Will Be Deleted",
        compute="_compute_summary",
    )
    confirm = fields.Boolean(
        string="I understand this deletion is permanent and cannot be undone",
        default=False,
    )

    @api.depends("conversation_ids")
    def _compute_summary(self):
        # sudo(): message record rules hide other teams' messages from
        # a plain search, but this wizard is admin-only (ACL + the
        # group check in action_open_purge_wizard) and must show the
        # EXACT count that action_purge_permanent will erase.
        Message = self.env["flousflow.whatsapp.message"].sudo()
        for wizard in self:
            lines = []
            for conversation in wizard.conversation_ids:
                # In the web dialog this compute first runs on a
                # virtual (onchange) record, where related records
                # carry NewId pseudo-ids that never match an integer
                # search domain — resolve the real (origin) id.
                conversation_id = conversation.id
                if isinstance(conversation_id, NewId):
                    conversation_id = conversation_id.origin
                count = Message.search_count(
                    [("conversation_id", "=", conversation_id)]
                )
                customer = (
                    conversation.partner_id.name
                    or conversation.customer_display_name
                    or "-"
                )
                lines.append(
                    _(
                        "%(ref)s — customer %(customer)s (%(phone)s) — "
                        "%(count)s message(s) will be permanently deleted.",
                        ref=conversation.name,
                        customer=customer,
                        phone=conversation.customer_phone_normalized,
                        count=count,
                    )
                )
            wizard.summary = "\n".join(lines)

    def action_confirm_purge(self):
        self.ensure_one()
        if not self.confirm:
            raise ValidationError(
                _(
                    "Tick the confirmation box to permanently delete "
                    "the selected conversation(s)."
                )
            )
        return self.conversation_ids.action_purge_permanent()

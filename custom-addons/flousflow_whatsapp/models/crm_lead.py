from odoo import fields, models


class CrmLead(models.Model):
    _inherit = "crm.lead"

    whatsapp_conversation_count = fields.Integer(compute="_compute_whatsapp_conversation_count")
    # Round 5 (2026-11-24): reverse link used ONLY by the Executive
    # Viewer lead record rule (security.xml,
    # rule_crm_lead_executive_whatsapp): an executive may read a lead
    # only when at least one linked conversation belongs to a company
    # they may read. A lead with no linked conversation has no join
    # row and stays invisible. No UI exposes this field to the
    # executive; the CRM list is not granted.
    whatsapp_conversation_ids = fields.One2many(
        "flousflow.whatsapp.conversation",
        "lead_id",
        string="WhatsApp Conversations",
    )

    def _compute_whatsapp_conversation_count(self):
        grouped = self.env["flousflow.whatsapp.conversation"]._read_group(
            [("lead_id", "in", self.ids)], ["lead_id"], ["__count"]
        )
        counts = {lead.id: count for lead, count in grouped}
        for lead in self:
            lead.whatsapp_conversation_count = counts.get(lead.id, 0)

    def action_open_whatsapp_conversations(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": "WhatsApp Conversations",
            "res_model": "flousflow.whatsapp.conversation", "view_mode": "list,form",
            "domain": [("lead_id", "=", self.id)],
            "context": {"default_lead_id": self.id, "default_partner_id": self.partner_id.id},
        }

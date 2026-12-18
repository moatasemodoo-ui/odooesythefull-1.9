# -*- coding: utf-8 -*-
from odoo import fields, models, _


class FlousflowWhatsappConversation(models.Model):
    _inherit = "flousflow.whatsapp.conversation"

    helpdesk_ticket_ids = fields.One2many(
        "esy.helpdesk.ticket", "conversation_id", string="Helpdesk Tickets"
    )
    helpdesk_ticket_count = fields.Integer(
        string="Tickets", compute="_compute_helpdesk_ticket_count"
    )

    def _compute_helpdesk_ticket_count(self):
        counts = self.env["esy.helpdesk.ticket"]._read_group(
            [("conversation_id", "in", self.ids)],
            ["conversation_id"],
            ["__count"],
        )
        mapped = {c.id: n for c, n in counts}
        for conversation in self:
            conversation.helpdesk_ticket_count = mapped.get(conversation.id, 0)

    def action_create_helpdesk_ticket(self):
        self.ensure_one()
        ticket = self.env["esy.helpdesk.ticket"].create(
            {
                "subject": _("WhatsApp conversation #%s", self.id),
                "conversation_id": self.id,
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Helpdesk Ticket"),
            "res_model": "esy.helpdesk.ticket",
            "res_id": ticket.id,
            "view_mode": "form",
            "target": "current",
        }

    def action_open_helpdesk_tickets(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Helpdesk Tickets"),
            "res_model": "esy.helpdesk.ticket",
            "view_mode": "list,form",
            "domain": [("conversation_id", "=", self.id)],
            "context": {"default_conversation_id": self.id},
        }

    def _register_outbound_response(self, message):
        """Keep linked tickets' first-response stamp in sync with the
        conversation's own SLA bookkeeping."""
        result = super()._register_outbound_response(message)
        tickets = self.env["esy.helpdesk.ticket"].search(
            [
                ("conversation_id", "in", self.ids),
                ("first_response_at", "=", False),
            ]
        )
        if tickets:
            tickets.write({"first_response_at": fields.Datetime.now()})
        return result

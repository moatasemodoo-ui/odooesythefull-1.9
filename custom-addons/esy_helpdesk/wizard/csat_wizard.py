# -*- coding: utf-8 -*-
"""Manual CSAT fallback: record a rating collected outside WhatsApp
(phone call, in person, another channel)."""
from odoo import fields, models, _
from odoo.exceptions import UserError


class EsyHelpdeskCsatWizard(models.TransientModel):
    _name = "esy.helpdesk.csat.wizard"
    _description = "Record Helpdesk Rating"

    ticket_id = fields.Many2one(
        "esy.helpdesk.ticket", required=True, ondelete="cascade"
    )
    rating = fields.Selection(
        [
            ("1", "1 - Poor"),
            ("2", "2"),
            ("3", "3"),
            ("4", "4"),
            ("5", "5 - Excellent"),
        ],
        required=True,
    )
    comment = fields.Text(string="Customer Comment")

    def action_record(self):
        self.ensure_one()
        if self.ticket_id.csat_state == "received":
            raise UserError(_("A rating was already recorded for this ticket."))
        self.ticket_id.write(
            {
                "csat_rating": int(self.rating),
                "csat_comment": self.comment or False,
                "csat_state": "received",
            }
        )
        self.ticket_id.message_post(
            body=_(
                "Rating recorded manually: %s/5.%s",
                self.rating,
                (" " + self.comment) if self.comment else "",
            )
        )
        return {"type": "ir.actions.act_window_close"}

# -*- coding: utf-8 -*-
"""Rejection requires a reason — collected through this wizard."""
from odoo import fields, models, _
from odoo.exceptions import UserError


class EsyApprovalRejectWizard(models.TransientModel):
    _name = "esy.approval.reject.wizard"
    _description = "Reject Approval Request"

    request_id = fields.Many2one(
        "esy.approval.request", required=True, readonly=True
    )
    reason = fields.Text(string="Rejection Reason", required=True)

    def action_reject(self):
        self.ensure_one()
        if not self.reason or not self.reason.strip():
            raise UserError(_("Please give a reason for the rejection."))
        self.request_id._do_reject(self.reason.strip())
        return {"type": "ir.actions.act_window_close"}

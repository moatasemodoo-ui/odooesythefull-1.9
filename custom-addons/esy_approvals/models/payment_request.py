# -*- coding: utf-8 -*-
"""Payment requests: the always-available approval document.

A lightweight internal document ("pay X to partner Y for Z") that
exists even when no accounting flow is involved yet. It is gated by
the ``payment_request`` approval scope: submitting routes it through
the category chain, and it can only be marked paid once the chain
has approved it (or when no category applies).
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EsyPaymentRequest(models.Model):
    _name = "esy.payment.request"
    _description = "ESY Payment Request"
    _inherit = ["mail.thread", "esy.approval.mixin"]
    _order = "create_date desc, id desc"

    _esy_approval_scope = "payment_request"

    name = fields.Char(
        default="/", copy=False, readonly=True, required=True, index=True
    )
    partner_id = fields.Many2one(
        "res.partner", string="Pay To", required=True, index=True
    )
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency", default=lambda self: self.env.company.currency_id
    )
    company_id = fields.Many2one(
        "res.company", default=lambda self: self.env.company, index=True
    )
    date = fields.Date(default=fields.Date.context_today)
    memo = fields.Text(string="Purpose")
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("submitted", "Submitted"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("paid", "Paid"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
        index=True,
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "esy.payment.request"
                ) or "/"
        return super().create(vals_list)

    def _esy_approval_amount(self):
        self.ensure_one()
        return self.amount

    def action_submit(self):
        for request in self:
            if request.state not in ("draft", "rejected"):
                raise UserError(_("This payment request cannot be submitted now."))
            if request._esy_find_category():
                request.action_request_approval()
                request.write(
                    {
                        "state": "approved"
                        if request.approval_state == "approved"
                        else "submitted"
                    }
                )
            else:
                # No approval configured for payment requests: the
                # submit itself is the decision point.
                request.write({"state": "approved", "approval_state": "approved"})
        return True

    def action_mark_paid(self):
        for request in self:
            if request.state == "approved":
                request.write({"state": "paid"})
            elif request.state == "submitted" and request.approval_state == "approved":
                request.write({"state": "paid"})
            else:
                raise UserError(
                    _(
                        "This payment request cannot be marked paid before "
                        "its approval is granted."
                    )
                )
        return True

    def action_cancel(self):
        for request in self:
            if request.state == "paid":
                raise UserError(_("A paid payment request cannot be cancelled."))
            request.write({"state": "cancelled"})
        return True

    def _esy_on_approval_decided(self, approval_request):
        super()._esy_on_approval_decided(approval_request)
        for request in self:
            if request.approval_request_id != approval_request:
                continue
            if approval_request.state == "approved" and request.state == "submitted":
                request.write({"state": "approved"})
            elif approval_request.state in (
                "rejected",
                "cancelled",
            ) and request.state == "submitted":
                request.write({"state": "rejected"})

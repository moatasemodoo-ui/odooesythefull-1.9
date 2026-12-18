# -*- coding: utf-8 -*-
"""Approval categories and their approver chains.

A category binds a document *scope* to an ordered chain of steps.
Each step carries a minimum amount: when a document is submitted,
only the steps whose minimum the amount reaches join its chain —
small documents are approved by one person, large ones climb the
whole chain.
"""
from odoo import api, fields, models

SCOPES = [
    ("payment_request", "Payment Request"),
    ("account_payment", "Account Payment"),
    ("purchase_order", "Purchase Order"),
    ("sale_discount", "Sale Order Discount"),
    ("generic", "Generic Document"),
]

# Document model behind each enforced scope (generic has none).
SCOPE_MODELS = {
    "account_payment": "account.payment",
    "purchase_order": "purchase.order",
    "sale_discount": "sale.order",
    "payment_request": "esy.payment.request",
}


class EsyApprovalCategory(models.Model):
    _name = "esy.approval.category"
    _description = "ESY Approval Category"
    _order = "scope, company_id, id"

    name = fields.Char(required=True)
    scope = fields.Selection(SCOPES, required=True, index=True)
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        help="Leave empty to apply to every company.",
        index=True,
    )
    max_discount_percent = fields.Float(
        string="Max Discount Without Approval (%)",
        default=10.0,
        help="Sale Discount scope only: orders with a line discount "
        "above this percentage need approval.",
    )
    step_ids = fields.One2many(
        "esy.approval.category.step", "category_id", string="Approver Chain"
    )
    active = fields.Boolean(default=True)
    description = fields.Text()

    @api.model
    def _find_for(self, scope, company, amount=0.0):
        """The category governing ``scope`` for ``company``.

        A company-specific category wins over a global one. ``amount``
        is accepted for API symmetry (tier filtering happens when the
        request chain is built, not here).
        """
        domain = [("scope", "=", scope), ("active", "=", True)]
        specific = self.search(
            domain + [("company_id", "=", company.id if company else False)],
            limit=1,
        )
        if specific:
            return specific
        return self.search(domain + [("company_id", "=", False)], limit=1)


class EsyApprovalCategoryStep(models.Model):
    _name = "esy.approval.category.step"
    _description = "ESY Approval Chain Step"
    _order = "category_id, sequence, id"

    category_id = fields.Many2one(
        "esy.approval.category", required=True, ondelete="cascade", index=True
    )
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    approver_type = fields.Selection(
        [("user", "Specific User"), ("group", "Group")],
        required=True,
        default="user",
    )
    user_id = fields.Many2one(
        "res.users",
        string="Approver",
        domain=[("share", "=", False)],
    )
    group_id = fields.Many2one("res.groups", string="Approver Group")
    min_amount = fields.Monetary(
        string="Applies From Amount",
        default=0.0,
        currency_field="currency_id",
        help="This step joins the chain when the document amount "
        "reaches this value.",
    )
    currency_id = fields.Many2one(
        "res.currency",
        default=lambda self: self.env.company.currency_id,
    )

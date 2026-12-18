# -*- coding: utf-8 -*-
"""Gate ``purchase.order.button_confirm`` behind the approval chain."""
from odoo import models


class PurchaseOrder(models.Model):
    _name = "purchase.order"
    _inherit = ["purchase.order", "esy.approval.mixin"]

    _esy_approval_scope = "purchase_order"

    def _esy_approval_amount(self):
        self.ensure_one()
        return self.amount_total

    def button_confirm(self):
        for order in self:
            order._esy_check_approval()
        return super().button_confirm()

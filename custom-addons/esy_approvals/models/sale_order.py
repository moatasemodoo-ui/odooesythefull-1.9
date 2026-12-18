# -*- coding: utf-8 -*-
"""Gate ``sale.order.action_confirm`` when a line discount exceeds
the category threshold (scope ``sale_discount``)."""
from odoo import models


class SaleOrder(models.Model):
    _name = "sale.order"
    _inherit = ["sale.order", "esy.approval.mixin"]

    _esy_approval_scope = "sale_discount"

    def _esy_approval_amount(self):
        self.ensure_one()
        return self.amount_total

    def _esy_max_discount(self):
        self.ensure_one()
        discounts = self.order_line.mapped("discount")
        return max(discounts) if discounts else 0.0

    def _esy_needs_approval(self):
        self.ensure_one()
        category = self._esy_find_category()
        if not category:
            return False
        return self._esy_max_discount() > (category.max_discount_percent or 0.0)

    def action_confirm(self):
        for order in self:
            order._esy_check_approval()
        return super().action_confirm()

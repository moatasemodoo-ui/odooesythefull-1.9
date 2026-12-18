# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import AccessError


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    def action_supermarket_price_update(self):
        """Open the price-update wizard from this purchase order."""
        self.ensure_one()
        if not self.env.user.has_group(
                'supermarket_management.group_supermarket_manager'):
            raise AccessError(_(
                'Only supermarket managers can update prices.'))
        wizard = self.env['supermarket.price.update']._build_from_lines(
            self.order_line, source_label=self.name)
        return wizard._open_action(_('Update Prices from Purchase Order'))

from datetime import datetime

from odoo import api, fields, models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    carpentry_order_ids = fields.One2many('carpentry.order', 'sale_order_id',
                                          'طلبات المنجرة', readonly=True)
    carpentry_order_count = fields.Integer('عدد طلبات المنجرة',
                                           compute='_compute_carpentry')
    has_carpentry_lines = fields.Boolean('فيه بنود منجرة',
                                         compute='_compute_carpentry')

    @api.depends('order_line.product_id', 'carpentry_order_ids')
    def _compute_carpentry(self):
        for order in self:
            order.carpentry_order_count = len(order.carpentry_order_ids)
            order.has_carpentry_lines = any(
                line.product_id.product_tmpl_id.carpentry_manufactured
                for line in order.order_line)

    def _carpentry_lines_vals(self):
        self.ensure_one()
        vals = []
        for line in self.order_line:
            template = line.product_id.product_tmpl_id
            if not template.carpentry_manufactured:
                continue
            vals.append((0, 0, {
                'product_id': line.product_id.id,
                'name': line.name or line.product_id.display_name,
                'qty': line.product_uom_qty,
                'unit_price': line.price_unit,
                'product_type': template.carpentry_category or 'other',
            }))
        return vals

    def _create_carpentry_order(self):
        """Create the carpentry order for this sale order, or return the
        existing (non-cancelled) one — idempotent by construction."""
        self.ensure_one()
        existing = self.carpentry_order_ids.filtered(
            lambda o: o.state != 'cancel')
        if existing:
            return existing[:1]
        line_vals = self._carpentry_lines_vals()
        if not line_vals:
            return self.env['carpentry.order']
        vals = {
            'partner_id': self.partner_id.id,
            'sale_order_id': self.id,
            'line_ids': line_vals,
        }
        delivery = self.commitment_date or self.expected_date
        if delivery:
            vals['delivery_date'] = delivery.date() \
                if isinstance(delivery, datetime) else delivery
        return self.env['carpentry.order'].create(vals)

    def action_create_carpentry_order(self):
        self.ensure_one()
        order = self._create_carpentry_order()
        if not order:
            raise UserError('لا توجد بنود مُصنَّعة في المنجرة في طلب البيع هذا.')
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'carpentry.order',
            'view_mode': 'form',
            'res_id': order.id,
            'target': 'current',
        }

    def action_view_carpentry_orders(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': 'طلبات المنجرة',
            'res_model': 'carpentry.order',
            'domain': [('sale_order_id', '=', self.id)],
            'context': {'default_sale_order_id': self.id},
        }
        if self.carpentry_order_count == 1:
            action.update(view_mode='form', res_id=self.carpentry_order_ids.id)
        else:
            action.update(view_mode='list,form')
        return action

    def action_confirm(self):
        res = super().action_confirm()
        for order in self:
            if order.has_carpentry_lines:
                order._create_carpentry_order()
        return res

# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockWarehouseOrderpoint(models.Model):
    _inherit = 'stock.warehouse.orderpoint'

    supermarket_below_min = fields.Boolean(
        string='Below Minimum', compute='_compute_supermarket_replenish')
    supermarket_qty_to_order = fields.Float(
        string='Suggested Qty', compute='_compute_supermarket_replenish',
        help='Quantity that brings stock back to the maximum level.')
    supermarket_supplier_id = fields.Many2one(
        'res.partner', string='Preferred Supplier',
        compute='_compute_supermarket_replenish')
    supermarket_last_price = fields.Float(
        string='Last Purchase Price',
        compute='_compute_supermarket_replenish')

    @api.depends('qty_on_hand', 'product_min_qty', 'product_max_qty',
                 'product_id')
    def _compute_supermarket_replenish(self):
        POLine = self.env['purchase.order.line']
        for op in self:
            on_hand = op.qty_on_hand
            op.supermarket_below_min = bool(
                op.product_min_qty > 0 and on_hand <= op.product_min_qty)
            op.supermarket_qty_to_order = max(
                (op.product_max_qty or op.product_min_qty) - on_hand,
                0.0) if op.supermarket_below_min else 0.0
            supplier = op.product_id.seller_ids[:1]
            op.supermarket_supplier_id = supplier.partner_id if supplier \
                else False
            last = POLine.search([
                ('product_id', '=', op.product_id.id),
                ('order_id.state', 'in', ('purchase', 'done')),
                ('company_id', '=', op.company_id.id),
            ], order='date_approve desc, id desc', limit=1)
            op.supermarket_last_price = last.price_unit if last else (
                supplier.price if supplier else
                op.product_id.standard_price)

    def action_supermarket_create_draft_po(self):
        """One-click draft purchase order(s) from replenishment lines.

        Selected orderpoints that are below their minimum are grouped
        by preferred supplier; each group becomes one draft PO with
        the suggested quantities at the last purchase price.
        """
        candidates = self.filtered('supermarket_below_min')
        if not candidates:
            raise UserError(_(
                'None of the selected lines is below its minimum '
                'quantity.'))
        by_supplier = {}
        for op in candidates:
            supplier = op.supermarket_supplier_id
            if not supplier:
                raise UserError(_(
                    'Product %(name)s has no supplier. Add one on the '
                    'product card first.',
                    name=op.product_id.display_name))
            by_supplier.setdefault(supplier, []).append(op)
        orders = self.env['purchase.order']
        for supplier, ops in by_supplier.items():
            order = self.env['purchase.order'].create({
                'partner_id': supplier.id,
                'company_id': ops[0].company_id.id,
                'order_line': [(0, 0, {
                    'product_id': op.product_id.id,
                    'product_qty': op.supermarket_qty_to_order,
                    'price_unit': op.supermarket_last_price,
                    'name': op.product_id.display_name,
                }) for op in ops],
            })
            orders |= order
        return {
            'type': 'ir.actions.act_window',
            'name': _('Draft Purchase Orders'),
            'res_model': 'purchase.order',
            'view_mode': 'list,form',
            'domain': [('id', 'in', orders.ids)],
        }

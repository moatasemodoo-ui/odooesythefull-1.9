# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PoultryFlockSale(models.Model):
    _name = 'poultry.flock.sale'
    _description = 'Flock Live Bird Sale'
    _order = 'date desc, id desc'

    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', related='flock_id.company_id',
        store=True, readonly=True)
    date = fields.Date('Date', required=True,
                       default=fields.Date.context_today)
    partner_id = fields.Many2one('res.partner', string='Customer',
                                 required=True)
    count = fields.Integer('Birds Sold', required=True)
    weight_kg = fields.Float('Total Weight (kg)', required=True)
    avg_weight_kg = fields.Float(
        'Average Weight (kg)', compute='_compute_amount', store=True)
    price_per_kg = fields.Float('Price per kg', required=True)
    amount = fields.Float(
        'Amount', compute='_compute_amount', store=True)
    sale_order_id = fields.Many2one('sale.order', string='Sale Order',
                                    readonly=True)
    note = fields.Char('Notes')

    @api.depends('weight_kg', 'price_per_kg', 'count')
    def _compute_amount(self):
        for sale in self:
            sale.amount = sale.weight_kg * sale.price_per_kg
            sale.avg_weight_kg = (sale.weight_kg / sale.count
                                  if sale.count else 0.0)

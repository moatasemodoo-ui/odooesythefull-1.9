# -*- coding: utf-8 -*-
from odoo import api, fields, models


class StockQuant(models.Model):
    _inherit = 'stock.quant'

    supermarket_days_to_expiry = fields.Integer(
        string='Days to Expiry', compute='_compute_supermarket_expiry',
        store=True,
        help='Days until the lot expires (negative once expired).')
    supermarket_expiry_bucket = fields.Selection(
        [('expired', 'Expired'), ('today', 'Expires Today'),
         ('d1', 'Expires in 1 Day'), ('d2', 'Expires in 2 Days'),
         ('d7', 'Within 7 days'), ('d30', 'Within 30 days'),
         ('later', 'Later')],
        string='Expiry Bucket', compute='_compute_supermarket_expiry',
        store=True)
    supermarket_value_at_risk = fields.Float(
        string='Value at Risk', compute='_compute_supermarket_expiry',
        store=True,
        help='Quantity on hand multiplied by the product cost '
             '(standard price). Computed in Python because the '
             'standard price is not a plain SQL column.')

    @api.depends('lot_id.expiration_date', 'quantity',
                 'product_id.standard_price')
    def _compute_supermarket_expiry(self):
        today = fields.Date.context_today(self)
        for quant in self:
            expiration = quant.lot_id.expiration_date if quant.lot_id \
                else False
            if not expiration:
                quant.supermarket_days_to_expiry = 0
                quant.supermarket_expiry_bucket = 'later'
                quant.supermarket_value_at_risk = 0.0
                continue
            days = (fields.Datetime.to_datetime(expiration).date()
                    - today).days
            quant.supermarket_days_to_expiry = days
            if days < 0:
                quant.supermarket_expiry_bucket = 'expired'
            elif days == 0:
                quant.supermarket_expiry_bucket = 'today'
            elif days == 1:
                quant.supermarket_expiry_bucket = 'd1'
            elif days == 2:
                quant.supermarket_expiry_bucket = 'd2'
            elif days <= 7:
                quant.supermarket_expiry_bucket = 'd7'
            elif days <= 30:
                quant.supermarket_expiry_bucket = 'd30'
            else:
                quant.supermarket_expiry_bucket = 'later'
            product = quant.product_id.with_company(quant.company_id.id) \
                if quant.company_id else quant.product_id
            quant.supermarket_value_at_risk = (
                quant.quantity * product.standard_price)

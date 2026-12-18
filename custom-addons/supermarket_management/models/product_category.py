# -*- coding: utf-8 -*-
from odoo import fields, models


class ProductCategory(models.Model):
    _inherit = 'product.category'

    supermarket_margin_percent = fields.Float(
        string='Supermarket Sale Margin %', default=0.0,
        help='Margin applied by the price-update wizard for products '
             'in this category. Zero falls back to the company '
             'default margin.')

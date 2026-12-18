# -*- coding: utf-8 -*-
from odoo import fields, models


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    contract_id = fields.Many2one(
        'esy.sale.contract', string='Sales Contract', copy=False,
        domain="[('partner_id', '=', partner_id)]",
        help='General sales contract this quotation / order belongs to.')

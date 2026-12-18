# -*- coding: utf-8 -*-
from odoo import fields, models


class PosConfig(models.Model):
    _inherit = 'pos.config'

    esy_receipt_enabled = fields.Boolean(
        string='Multi-Copy Receipts', default=True)
    esy_receipt_copy_ids = fields.One2many(
        'esy.pos.receipt.copy', 'config_id', string='Receipt Copies')

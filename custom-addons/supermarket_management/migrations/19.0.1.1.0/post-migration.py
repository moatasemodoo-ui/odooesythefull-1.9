# -*- coding: utf-8 -*-
"""Recompute the stored expiry buckets after the bucket scale gained
the today / d1 / d2 values in 19.0.1.1.0: lots that used to read 'd7'
may now belong to a finer bucket."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    quants = env['stock.quant'].search([('lot_id', '!=', False)])
    if quants:
        quants._compute_supermarket_expiry()
        quants.flush_recordset()

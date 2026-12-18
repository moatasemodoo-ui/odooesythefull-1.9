# -*- coding: utf-8 -*-
"""19.0.1.3.0: a product flagged "Has Expiry Date" must be
lot-tracked with core expiration dates enabled, otherwise a receipt
has nowhere to enter the lot/expiry. Sync products flagged before
the create/write synchronisation existed."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    templates = env['product.template'].search(
        [('supermarket_has_expiry', '=', True)])
    for tmpl in templates:
        vals = {}
        if tmpl.tracking == 'none':
            vals['tracking'] = 'lot'
        if not tmpl.use_expiration_date:
            vals['use_expiration_date'] = True
        if vals:
            tmpl.write(vals)

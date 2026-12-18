# -*- coding: utf-8 -*-
"""19.0.1.1.0 post-migration: mark the seeded poultry products.

data.xml is noupdate=1, so the new product.template fields
(is_poultry_product / poultry_purpose) are not backfilled on upgrade.
Set them here by xmlid:
  feed (starter / grower / finisher) -> consumption
  live broiler, eggs                 -> sale
The new showroom product is created by data.xml itself.
"""
from odoo import api


def migrate(cr, version):
    env = api.Environment(cr, 1, {})
    marks = {
        'poultry_farm.product_feed_starter': 'consumption',
        'poultry_farm.product_feed_grower': 'consumption',
        'poultry_farm.product_feed_finisher': 'consumption',
        'poultry_farm.product_live_broiler': 'sale',
        'poultry_farm.product_egg': 'sale',
    }
    for xmlid, purpose in marks.items():
        template = env.ref(xmlid, raise_if_not_found=False)
        if template:
            template.write({
                'is_poultry_product': True,
                'poultry_purpose': purpose,
            })

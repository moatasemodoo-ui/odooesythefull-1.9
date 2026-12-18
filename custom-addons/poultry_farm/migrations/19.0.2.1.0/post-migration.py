# -*- coding: utf-8 -*-
"""19.0.2.1.0 post-migration: backfill feed/treatment line prices.

Feed and treatment line costs are now quantity x unit_price.  Existing
lines start with unit_price = 0 (new column); fill it from the product
default (product cost, else last purchase price) wherever a price
exists, so priced products show their cost immediately after upgrade.
Lines whose product has no price keep 0 until a price is entered.

Also force flock cost recomputation: the upgrade computes the new
water_cost field but does not cascade into total_cost for existing
flocks, so refresh the money chain explicitly.
"""
from odoo import api

from odoo.addons.poultry_farm.models.poultry_daily_log import (
    _product_default_price)


def migrate(cr, version):
    env = api.Environment(cr, 1, {})
    kg = env.ref('uom.product_uom_kgm')
    for line in env['poultry.daily.log.feed'].search([]):
        if not line.unit_price and line.product_id:
            price = _product_default_price(
                env, line.product_id, line.log_id.company_id, kg)
            if price:
                line.unit_price = price
    for line in env['poultry.daily.log.treatment'].search([]):
        if not line.unit_price and line.product_id:
            price = _product_default_price(
                env, line.product_id, line.log_id.company_id,
                line.product_id.uom_id)
            if price:
                line.unit_price = price

    flocks = env['poultry.flock'].search([])
    flocks._compute_feed_totals()
    flocks._compute_water_cost()
    flocks._compute_money()
    env.flush_all()

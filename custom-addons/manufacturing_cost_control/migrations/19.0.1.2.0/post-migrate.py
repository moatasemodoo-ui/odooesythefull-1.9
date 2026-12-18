# -*- coding: utf-8 -*-
# Item 7 upgrade: seed scrap reasons + scrap-loss accounting account
# and point the inventory-usage (scrap) location at it.  Idempotent;
# see hooks.ensure_scrap_waste_setup.
from odoo import SUPERUSER_ID, api

from odoo.addons.manufacturing_cost_control.hooks import (
    ensure_scrap_waste_setup,
)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    ensure_scrap_waste_setup(env)

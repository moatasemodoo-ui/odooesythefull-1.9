# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
"""Apply the shipped «المحاسبة» name for the Accounting root menu.

Verified on Odoo 19: ``post_init_hook`` runs on fresh installs but
NOT on module upgrades, so an existing install upgrading to
19.0.43.1.0 would keep showing «الفوترة» — the Arabic value core
stored for the menu's pre-rename source string ("Invoicing") —
unless the module's translations are reloaded with overwrite,
which is what ``hooks.apply_shipped_translations`` does on fresh
installs.  This post-migration performs the same reload for
upgrades.  Idempotent; nothing is deleted.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    module = env['ir.module.module'].search(
        [('name', '=', 'flousflow_accounting')])
    if module:
        module._update_translations(overwrite=True)

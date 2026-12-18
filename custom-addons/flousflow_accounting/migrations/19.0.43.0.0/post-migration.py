# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
"""Create the ready-made e-wallet journals on EXISTING installs.

Verified on Odoo 19: ``post_init_hook`` runs on fresh installs but
NOT on module upgrades, so an existing company upgrading to
19.0.43.0.0 would not get the wallets from the hook alone.  This
post-migration runs the same idempotent find-or-create ensure
(``flousflow.ewallet.setup``) for every configured company.
Fresh installs are covered by the post-init hook; chart (re)loads
by the chart-template hook.  Nothing is deleted, and a company
that already has a journal with a wallet code keeps it as is.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    if 'flousflow.ewallet.setup' not in env:
        return
    setup = env['flousflow.ewallet.setup']
    for company in env['res.company'].search([]):
        if company.chart_template or company._existing_accounting():
            setup.ensure_all(company)

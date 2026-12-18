# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
"""Re-ensure the ready-made e-wallet journals after a chart load.

Same reason and shape as carpentry_workshop's hook: Odoo 19 core
(``account.chart.template._load``) deletes every pre-existing
``account.journal`` of a root company when a chart template is
first applied to it (the TEMPLATE_MODELS wipe).  On a fresh
single-shot install the chart is applied *after* all addons load,
so wallet journals created by this module's post-init hook would
be wiped again before the installer finishes.  Hooking the end of
``_load`` re-runs the idempotent ensure, so the four wallets hold
on fresh installs as well as upgrades.  Find-or-create only —
nothing is ever deleted here.
"""
from odoo import models


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    def _load(self, template_code, company, install_demo,
              force_create=True):
        res = super()._load(
            template_code, company, install_demo,
            force_create=force_create)
        if company and 'flousflow.ewallet.setup' in self.env:
            company = self.env['res.company'].browse(company.id)
            if company.exists():
                self.env['flousflow.ewallet.setup'].ensure_all(company)
        return res

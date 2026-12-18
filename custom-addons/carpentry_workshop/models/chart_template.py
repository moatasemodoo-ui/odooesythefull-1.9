# -*- coding: utf-8 -*-
"""Re-ensure the workshop setup after a chart of accounts is loaded.

Odoo 19 core (``account.chart.template._load``) deletes every
pre-existing ``account.journal`` of a root company when a chart
template is first applied to it (the TEMPLATE_MODELS wipe).  On a
fresh single-shot install the localization chart is applied *after*
all addons load, so the cash journal «يومية المنجرة» created by this
module's post-init hook is wiped again before the installer finishes
(the warehouse survives — stock models are not template models).

Hooking the end of ``_load`` makes the owner's rule — one workshop
warehouse and one workshop journal per company — hold on fresh
installs too, not only via the lazy ensure in the order/payment
flows.  Idempotent: ``ensure_all`` is find-or-create.
"""
from odoo import api, models


class AccountChartTemplate(models.AbstractModel):
    _inherit = 'account.chart.template'

    def _load(self, template_code, company, install_demo,
              force_create=True):
        res = super()._load(
            template_code, company, install_demo,
            force_create=force_create)
        if company and 'carpentry.workshop.setup' in self.env:
            company = self.env['res.company'].browse(company.id)
            if company.exists():
                self.env['carpentry.workshop.setup'].ensure_all(company)
        return res

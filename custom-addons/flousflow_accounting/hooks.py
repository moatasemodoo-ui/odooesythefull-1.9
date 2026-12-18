# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting


def apply_shipped_translations(env):
    """Reload this module's translations with overwrite enabled.

    This module renames the core Accounting root menu (core source
    string "Invoicing" -> "Accounting", views/menu.xml) and ships
    the Arabic name for it in its i18n files (model:ir.ui.menu,
    name:account.menu_finance -> «المحاسبة»).  The Arabic value core
    shipped for the old source («الفوترة») is stored on the record
    before this module loads; it survives the rename (a translated
    field write only replaces the source-language value) and it
    survives a normal translation load, whose merge keeps existing
    values unless overwrite is requested — so the launcher kept
    showing «الفوترة».  Reloading the module's terms with
    overwrite=True makes the shipped translation the stored value.
    Idempotent: the importer merge leaves equal values untouched.
    The same call runs from the 19.0.43.1.0 post-migration, because
    this hook does not re-run on module upgrades.
    """
    module = env['ir.module.module'].search(
        [('name', '=', 'flousflow_accounting')])
    if module:
        module._update_translations(overwrite=True)


def post_init_hook(env):
    """Auto-load a safe chart of accounts for every unconfigured company.

    Country-specific Odoo localizations remain authoritative. Branches inherit
    their parent chart, and only companies without a standard localization use
    the FlousFlow generic chart.
    """
    chart_template = env['account.chart.template']
    for company in env['res.company'].search([]):
        if company.chart_template or company._existing_accounting():
            # Never replace configured accounting or touch existing entries.
            continue
        template_code = chart_template._flousflow_template_for_company(company)
        chart_template.try_loading(template_code, company)
    # Ready-made e-wallet journals (owner order 2026-11-28): every
    # company whose accounting is configured gets the four wallets
    # exactly once.  Find-or-create throughout.  Three layers cover
    # every path: this post-init hook for FRESH installs (it does
    # not re-run on module upgrades), the 19.0.43.0.0 post-migration
    # for UPGRADES of existing installs, and the chart-template
    # hook after any later chart (re)load, whose core wipe would
    # otherwise remove journals created earlier.
    if 'flousflow.ewallet.setup' in env:
        setup = env['flousflow.ewallet.setup']
        for company in env['res.company'].search([]):
            if company.chart_template or company._existing_accounting():
                setup.ensure_all(company)
    # Accounting root menu must read «المحاسبة» in Arabic, not the
    # «الفوترة» core stored for the pre-rename source string.
    apply_shipped_translations(env)

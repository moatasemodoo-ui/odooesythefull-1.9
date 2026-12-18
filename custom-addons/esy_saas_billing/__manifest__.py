# -*- coding: utf-8 -*-
{
    "name": "OdooESY SaaS Billing",
    "version": "19.0.1.1.0",
    "category": "Administration",
    "summary": "Native SaaS billing on the esy_saas_manager tenant "
               "model: per-tenant subscriptions, period invoices on "
               "the provider's own books, payment-driven renewal and "
               "non-payment escalation through the existing agent "
               "expiry contract.",
    "description": """
OdooESY SaaS Billing (provider control database only)
=====================================================

Companion to ``esy_saas_manager``. Install ONLY in the provider
control database, next to the manager — never in a tenant database.

* One subscription per tenant: package, billing period (monthly /
  annual), start date, next due date, state.
* Prices are PARAMETERS, never code: ``esy_saas_billing.price_<code>``
  per package plus ``esy_saas_billing.currency`` and
  ``esy_saas_billing.grace_days`` (Settings -> SaaS Billing, or
  ir.config_parameter). They ship EMPTY on purpose — the owner has
  not set prices yet. While a package's price is unset, the billing
  run creates NO invoice for its periods and logs a visible
  "price not set" event on the subscription instead of advancing
  silently.
* A daily run (and a manual "Run billing now") generates each due
  period's draft customer invoice on the provider's own company,
  addressed to the tenant's billing contact. A period is identified
  by a unique key per subscription, so a period can never be
  invoiced twice.
* Payments are registered by the provider with core accounting
  flows on those invoices; the billing run reads the invoice's own
  payment state — there is no parallel ledger.
* Renewal / block linkage rides the EXISTING tenant contract: the
  run keeps the tenant's ``esy_saas.expiry_date`` parameter (the
  exact parameter esy_saas_agent's ladder honours) at the end of
  the current paid-up period. An invoice left unpaid past the
  configured grace pulls the expiry back to the paid-through date,
  so the agent's own warning / read-only-grace / block ladder
  engages — and paying the invoice restores the expiry on the next
  run. The provider account bypass is the agent's, untouched.
* Sector add-ons (esy_saas_manager 19.0.2) are billing-neutral:
  they carry no prices and are never invoiced by this module.
""",
    "author": "OdooESY",
    "website": "https://odooesy.com",
    "license": "LGPL-3",
    "depends": ["esy_saas_manager", "account"],
    "data": [
        "security/ir.model.access.csv",
        "data/cron.xml",
        "views/subscription_views.xml",
        "views/tenant_views.xml",
        "views/settings_views.xml",
        "views/menus.xml",
    ],
    "post_init_hook": "_post_init_hook",
    "installable": True,
    "application": False,
    "auto_install": False,
}

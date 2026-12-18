# -*- coding: utf-8 -*-
{
    "name": "OdooESY SaaS Manager",
    "version": "19.0.2.5.0",
    "category": "Administration",
    "summary": "Provider control console for OdooESY SaaS tenants: "
               "packages, per-tenant sector add-ons, trials, expiry, "
               "suspend/renew, remote package upgrade/downgrade over "
               "XML-RPC.",
    "description": """
OdooESY SaaS Manager (provider console)
=======================================

Install ONLY in the dedicated control database (named ``control``,
served as control.<base-domain>). Never install it in a tenant
database and never give a client access to it.

* Packages are data: the 3 cumulative OdooESY packages (basic /
  commercial / full) with their module lists and per-plan user limits.
* Sector add-ons are a separate, per-tenant layer ON TOP of the
  package: the provider ticks the activity add-ons (carpentry,
  poultry, supermarket…) a tenant gets, and they are installed into
  that tenant's database through the same machinery — at provisioning
  (``--sectors`` on the CLI) or later via "Apply sectors". Sector
  modules belong to NO package (the layers are kept disjoint), the
  tenant-side record of the allowed set is the ``esy_saas.sectors``
  parameter, and activation is one-way: removal is a separate,
  explicitly confirmed operation, never a side effect.
* Tenants: one record per client database — subdomain, package,
  sectors, state (draft / trial / active / suspended / expired),
  expiry, days-remaining + expiring-soon flags.
* Remote control over XML-RPC using the provider account that
  provisioning created inside the tenant (``esy-admin``): sync status,
  renew, suspend / reactivate, convert trial, upgrade / downgrade the
  package (module diff computed here, applied there).
* Provisioning itself is a CLI (tools/saas/provision_tenant.py): the
  tenant form shows the exact command and keeps an operation log.
  Creating databases from a web page is deliberately NOT offered —
  the database manager stays locked (list_db = False).

All models are locked to the ``SaaS Administrator`` group; the stored
per-tenant provider passwords are visible to that group only.
""",
    "author": "OdooESY",
    "website": "https://odooesy.com",
    "license": "LGPL-3",
    "depends": ["base", "mail"],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "data/packages.xml",
        "data/sectors.xml",
        "data/cron.xml",
        "views/package_views.xml",
        "views/sector_views.xml",
        "views/tenant_views.xml",
        "views/operation_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}

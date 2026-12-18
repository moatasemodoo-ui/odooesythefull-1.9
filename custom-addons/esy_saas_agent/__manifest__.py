# -*- coding: utf-8 -*-
{
    "name": "OdooESY SaaS Agent",
    "version": "19.0.1.3.0",
    "category": "Administration",
    "summary": "In-tenant SaaS agent: plan/expiry enforcement, warning "
               "ladder, read-only grace period, per-plan user limit, package guard (company manager cannot install modules or grant groups beyond the purchased package).",
    "description": """
OdooESY SaaS Agent
==================

Installed ONLY inside tenant databases created by
``tools/saas/provision_tenant.py``. It reads the tenant's subscription
from ``ir.config_parameter`` (written by provisioning / by the provider
console ``esy_saas_manager`` over XML-RPC):

* ``esy_saas.plan`` — package code (basic / commercial / full)
* ``esy_saas.state`` — trial / active / suspended
* ``esy_saas.expiry_date`` — subscription (or trial) end date
* ``esy_saas.grace_days`` — read-only grace days after expiry (default 7)
* ``esy_saas.max_users`` — internal-user limit of the plan (0 = unlimited)
* ``esy_saas.provider_login`` — provider account that always gets in
  (default ``esy-admin``)
* ``esy_saas.tenant_admin_login`` — client admin warned before expiry

Enforcement ladder (modelled on Odoo Online's countdown + the Arabic
market's softer practice — never a surprise hard block):

    healthy -> warnings at 7/3/1 days (mail + chatter to the tenant
    admin, triggered at login and by a daily cron) -> expiry ->
    READ-ONLY grace (tenant users can view/print/export, cannot
    create/write/unlink) -> after grace: login blocked with a friendly
    Arabic message. The provider account bypasses every stage.

If the parameters are absent the database is NOT a SaaS tenant (local
install) and nothing is enforced at all.
""",
    "author": "OdooESY",
    "website": "https://odooesy.com",
    "license": "LGPL-3",
    "depends": ["base", "mail"],
    "data": [
        "security/groups.xml",
        "security/ir.model.access.csv",
        "security/rules.xml",
        "data/cron.xml",
    ],
    "installable": True,
    "application": False,
    "auto_install": False,
}

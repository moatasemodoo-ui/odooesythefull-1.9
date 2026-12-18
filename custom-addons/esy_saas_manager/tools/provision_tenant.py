#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Provision one OdooESY SaaS tenant database.

Operator CLI — run on the SaaS host (inside the web container or on a
management box with odoo-bin + the SaaS config). It follows the tree's
authoritative install procedure (README.md) exactly:

  1. create the DB with base + Arabic loaded FIRST
     (``-i base --load-language=ar_001``)
  2. activate English (``res.lang._activate_lang('en_US')`` — the
     load-language step leaves en_US inactive)
  3. install the package modules + any ``--sectors`` add-ons +
     ``esy_saas_agent`` in ONE shot (never layered onto a base-only DB
     across server runs — registry poisoning rule). Sectors are the
     per-tenant extras layer: they belong to no package, are validated
     against the catalogue in packages.json, and are recorded in the
     tenant as the ``esy_saas.sectors`` parameter so the provider
     console can reconcile them on every sync.
  4. create the provider account (``esy-admin``, generated password)
     and the client admin, set the company name, and write the agent
     parameters (plan / state / expiry / grace / user limit / sectors)

Trials (--state trial) always install the FULL package with unlimited
users for the trial window (market standard: 14 days, everything in,
no card); the chosen package is recorded and applied on conversion by
the manager console.

Prints ONE JSON object on stdout (the provider password appears ONLY
there — store it in deploy/saas/tenants/<tenant>.env and in the
manager's tenant record immediately).

Restricted-PostgreSQL note: on the production SaaS stack the Odoo PG
role has NOCREATEDB, so the operator pre-creates the empty database
owned by the app role (see docs/SAAS-OPERATIONS.md); odoo-bin then
initialises the existing empty DB. On a plain install (PG role may
create DBs) odoo-bin creates it itself. This script works both ways.
"""
import argparse
import base64
import json
import os
import secrets
import subprocess
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))


def load_packages():
    with open(os.path.join(HERE, "packages.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    return {k: v for k, v in data.items()
            if not k.startswith("_") and isinstance(v, dict)}


def load_sectors():
    with open(os.path.join(HERE, "packages.json"), encoding="utf-8") as fh:
        data = json.load(fh)
    return list(data.get("sectors") or [])


def run(cmd, **kwargs):
    print("+ %s" % " ".join(cmd), file=sys.stderr)
    proc = subprocess.run(cmd, **kwargs)
    if proc.returncode != 0:
        raise SystemExit(
            "FAILED (exit %s): %s" % (proc.returncode, " ".join(cmd)))


def shell(odoo_bin, config, db, code):
    cmd = [odoo_bin, "shell", "-c", config, "-d", db, "--no-http"]
    print("+ %s  <shell script>" % " ".join(cmd), file=sys.stderr)
    proc = subprocess.run(cmd, input=code, text=True)
    if proc.returncode != 0:
        raise SystemExit("FAILED shell step on %s" % db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True,
                        help="odoo.conf of the SaaS instance")
    parser.add_argument("--odoo-bin", default="odoo",
                        help="odoo-bin/odoo executable (default: odoo)")
    parser.add_argument("--db", required=True)
    parser.add_argument("--subdomain", required=True)
    parser.add_argument("--package", default="basic",
                        choices=["basic", "commercial", "full"])
    parser.add_argument("--company", default="")
    parser.add_argument("--admin-login", default="admin")
    parser.add_argument("--admin-email", default="")
    parser.add_argument("--admin-password", default="",
                        help="client admin password (generated if empty)")
    parser.add_argument("--provider-login", default="esy-admin")
    parser.add_argument("--provider-password", default="",
                        help="provider password (generated if empty; "
                             "the panel button passes the one it "
                             "already stored on the tenant)")
    parser.add_argument("--state", default="trial",
                        choices=["trial", "active"])
    parser.add_argument("--days", type=int, default=14,
                        help="days until expiry (14 for trials)")
    parser.add_argument("--grace-days", type=int, default=7)
    parser.add_argument("--logo", default="",
                        help="optional company logo file (placeholder "
                             "branding); PNG/JPG")
    parser.add_argument("--sectors", default="",
                        help="comma-separated sector add-on modules "
                             "for THIS tenant only (catalogue in "
                             "packages.json); installed with the "
                             "package in one shot and recorded as "
                             "esy_saas.sectors")
    args = parser.parse_args()

    packages = load_packages()
    sector_modules = []
    if args.sectors:
        catalogue = load_sectors()
        for name in args.sectors.split(","):
            name = name.strip()
            if not name:
                continue
            if name not in catalogue:
                raise SystemExit(
                    "Unknown sector %r — catalogue: %s"
                    % (name, ", ".join(catalogue)))
            if name not in sector_modules:
                sector_modules.append(name)
    provider_password = args.provider_password or secrets.token_urlsafe(18)
    admin_password = args.admin_password or secrets.token_urlsafe(12)
    expiry = date.today() + timedelta(days=args.days)

    if args.state == "trial":
        modules = packages["full"]["modules"]
        max_users = 0
    else:
        modules = packages[args.package]["modules"]
        max_users = packages[args.package]["max_users"]
    install_list = ",".join(modules + sector_modules + ["esy_saas_agent"])

    # 1) Base + Arabic first.
    run([args.odoo_bin, "-c", args.config, "-d", args.db,
         "-i", "base", "--load-language=ar_001",
         "--without-demo=all", "--stop-after-init"])

    # 2) Activate English.
    shell(args.odoo_bin, args.config, args.db,
          "env['res.lang']._activate_lang('en_US')\n"
          "env.cr.commit()\n")

    # 3) Package + agent, single shot.
    run([args.odoo_bin, "-c", args.config, "-d", args.db,
         "-i", install_list, "--stop-after-init"])

    # 4) Users, company branding, agent parameters.
    logo_b64 = ""
    if args.logo and os.path.exists(args.logo):
        with open(args.logo, "rb") as fh:
            logo_b64 = base64.b64encode(fh.read()).decode()
    setup = """
import base64
ICP = env['ir.config_parameter'].sudo()
Users = env['res.users'].sudo()
system_group = env.ref('base.group_system')
user_group = env.ref('base.group_user')

company = env['res.company'].sudo().browse(1)
if %(company)r:
    company.write({'name': %(company)r})
    company.partner_id.write({'name': %(company)r})
if %(logo)r:
    company.write({'logo': %(logo)r})

provider = Users.search([('login', '=', %(provider_login)r)], limit=1)
if not provider:
    provider = Users.create({
        'name': 'OdooESY Provider',
        'login': %(provider_login)r,
        'password': %(provider_password)r,
        'group_ids': [(6, 0, [user_group.id, system_group.id])],
    })
else:
    provider.write({'password': %(provider_password)r, 'active': True})

admin = Users.search([('login', '=', %(admin_login)r)], limit=1)
if not admin:
    admin = Users.create({
        'name': %(company)r or 'Company Admin',
        'login': %(admin_login)r,
        'password': %(admin_password)r,
        'email': %(admin_email)r,
        'group_ids': [(6, 0, [user_group.id, system_group.id])],
    })
else:
    admin.write({'password': %(admin_password)r, 'active': True})
    if %(admin_email)r:
        admin.write({'email': %(admin_email)r})

params = {
    'esy_saas.plan': %(plan)r,
    'esy_saas.state': %(state)r,
    'esy_saas.expiry_date': %(expiry)r,
    'esy_saas.grace_days': %(grace)r,
    'esy_saas.max_users': %(max_users)r,
    'esy_saas.provider_login': %(provider_login)r,
    'esy_saas.tenant_admin_login': %(admin_login)r,
    'esy_saas.sectors': %(sectors)r,
    'esy_saas.subdomain': %(subdomain)r,
    'esy_saas.days_left': %(days)r,
    'esy_saas.warn_stage': '',
}
for key, value in params.items():
    ICP.set_param(key, value)
env.cr.commit()
print('SETUP_DONE')
""" % {
        "company": args.company,
        "logo": logo_b64,
        "provider_login": args.provider_login,
        "provider_password": provider_password,
        "admin_login": args.admin_login,
        "admin_password": admin_password,
        "admin_email": args.admin_email,
        "plan": args.package,
        "state": args.state,
        "sectors": ",".join(sector_modules),
        "expiry": expiry.isoformat(),
        "grace": str(args.grace_days),
        "max_users": str(max_users),
        "subdomain": args.subdomain,
        "days": str(args.days),
    }
    shell(args.odoo_bin, args.config, args.db, setup)

    summary = {
        "db": args.db,
        "subdomain": args.subdomain,
        "package": args.package,
        "installed_package": "full" if args.state == "trial"
                             else args.package,
        "state": args.state,
        "expiry_date": expiry.isoformat(),
        "grace_days": args.grace_days,
        "max_users": max_users,
        "modules": modules,
        "sectors": sector_modules,
        "provider_login": args.provider_login,
        "provider_password": provider_password,
        "admin_login": args.admin_login,
        "admin_password": admin_password,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

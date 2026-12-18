# -*- coding: utf-8 -*-
{
    "name": "ESY Admin Tools",
    "version": "19.0.1.0.0",
    "category": "Administration",
    "summary": "Rule-based audit log (who changed what, when) and scheduled database backups.",
    "description": """
ESY Admin Tools
===============

The trust baseline for a self-hosted ERP:

- **Audit log** — administrators declare rules (model + optional field
  list + create/write/unlink switches); every matching change is
  recorded with the user, the record and a human-readable summary of
  the old and new values. Only ruled models are hooked, so normal
  writes on every other model pay a single dictionary lookup.
  Models that already use ``mail.thread`` field tracking keep their
  chatter history as usual — this log adds the cross-model,
  admin-owned trail on top of it.
- **Automated backups** — a daily scheduled action (and a "Backup
  Now" wizard) dumps the current database plus its filestore to a
  local directory through Odoo's own ``odoo.service.db`` dump
  mechanism, keeps a run history (success/failure, size) and prunes
  old backups to the configured retention count.

Clean-room implementation for Odoo 19 Community; no third-party code.
""",
    "author": "Odoo.Esy",
    "website": "https://odoo.esy",
    "license": "LGPL-3",
    "depends": ["base", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/backup_cron.xml",
        "views/audit_rule_views.xml",
        "views/audit_log_views.xml",
        "views/backup_views.xml",
        "wizard/backup_wizard_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}

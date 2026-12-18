# -*- coding: utf-8 -*-
{
    "name": "ESY Executive Dashboard",
    "version": "19.0.1.0.0",
    "category": "Productivity",
    "summary": "Executive BI home: sales, cash, overdue, stock, CRM, WhatsApp and HR KPIs on one screen.",
    "description": """
ESY Executive Dashboard
=======================

One home screen for the business owner, aggregating the KPIs that
matter across the installed ESY modules:

- Sales: today's and this month's confirmed sales.
- Finance: cash & bank balance, overdue receivables and payables.
- Inventory: current stock value (internal locations).
- CRM: open opportunity pipeline value.
- WhatsApp: conversations started today and the unassigned queue.
- HR: employees present right now.

The dashboard has **no hard dependency** on any of those apps: each
KPI block is computed only when its model exists in the registry, so
the same addon works on a sales-only install and on the full suite.
All figures are filtered to the current company and computed on the
server when the screen opens (or when Refresh is pressed) — plain
Odoo views, no fragile client-side code.
""",
    "author": "Odoo.Esy",
    "website": "https://odoo.esy",
    "license": "LGPL-3",
    "depends": ["base", "web"],
    "data": [
        "security/ir.model.access.csv",
        "views/dashboard_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}

{
    "name": "FlousFlow Smart Obligations",
    "version": "19.0.1.0.0",
    "category": "Accounting",
    "summary": "Track expense obligations, due dates, reminders and reconciled payments",
    "author": "FlousFlow",
    "license": "LGPL-3",
    "depends": ["account", "mail"],
    "data": [
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "views/obligation_views.xml",
        "views/account_move_views.xml",
    ],
    "application": True,
    "installable": True,
}

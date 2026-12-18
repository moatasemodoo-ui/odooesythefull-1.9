{
    "name": "Purple Checkbox Theme",
    "version": "19.0.1.1.0",
    'author': 'OdooESY',
    'website': 'https://odooesy.com',
    "category": "Hidden/Tools",
    "summary": "Clear purple checked boxes in the Odoo backend",
    'description': 'Clear purple checked boxes in the Odoo backend',
    "license": "LGPL-3",
    "depends": ["web"],
    "assets": {
        "web.assets_backend": [
            "purple_checkbox_theme/static/src/scss/purple_checkboxes.scss",
        ],
    },
    "installable": True,
    "application": False,
}

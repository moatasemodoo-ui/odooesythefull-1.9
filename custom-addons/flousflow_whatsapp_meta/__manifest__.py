{
    "name": "FlousFlow WhatsApp - Meta Cloud API",
    "version": "19.0.1.2.1",
    'website': 'https://odooesy.com',
    "category": "Sales/CRM",
    "summary": "Meta WhatsApp Cloud API connector for FlousFlow WhatsApp",
    "description": "Connects the FlousFlow Odoo 19 Community inbox to Meta WhatsApp Cloud API. Keeps the original inbox, routing, CRM, Sales and Accounting features.",
    "author": "Mohammed (integration addon) / Flous Flow (base addon attribution retained)",
    "license": "LGPL-3",
    "icon": "flousflow_whatsapp_meta/static/description/icon.png",
    "depends": ["flousflow_whatsapp", "web"],
    "data": [
        "views/meta_settings_views.xml",
        "views/number_meta_views.xml",
        "data/meta_cron.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "flousflow_whatsapp_meta/static/src/js/embedded_signup.js",
            "flousflow_whatsapp_meta/static/src/js/embedded_signup.xml",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}

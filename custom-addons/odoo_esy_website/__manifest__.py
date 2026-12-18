# -*- coding: utf-8 -*-
{
    'name': 'Odoo.ESY Website',
    'version': '19.0.2.5.1',
    'category': 'Website/Website',
    'summary': 'The public Odoo.ESY product website: Arabic marketing pages, packages with owner-filled price slots, live-demo requests into CRM.',
    'description': """
Odoo.ESY Website
================

The public product website for Odoo.ESY, built as module data
(website.page records + QWeb templates) — never as website-builder
blocks — so the identical site installs on any public deployment.

Owner rule (2026-11-30): every value the owner has not decided yet
is a parameter-driven slot that renders «غير محدد» (Not specified)
while unset and is filled later from Settings with no code change:

* Package prices: ir.config_parameter esy_website.price_basic /
  price_commercial / price_full (+ esy_website.price_currency),
  all shipping EMPTY.
* Public contact number: esy_website.public_number, shipping
  EMPTY. The WhatsApp floating button renders only when it is set;
  the paired system number is never published (owner decision).
* Domain: nothing is hard-coded; the site runs on whatever origin
  serves it until the owner buys the final domain.

Content follows the approved plan's honesty rules: only proven
features are claimed, ZATCA is described as «جاهز للربط»
(ready to connect) only, no prices and no invented customer
counts or testimonials anywhere.

This module is NOT part of the default addon set; it is installed
explicitly on public deployments only.
""",
    'author': 'Odoo.Esy',
    'website': 'https://odoo.esy',
    'license': 'LGPL-3',
    'icon': 'odoo_esy_website/static/description/icon.png',
    'depends': ['website', 'website_crm'],
    'data': [
        'security/ir.model.access.csv',
        'views/layout_templates.xml',
        'views/pages_ar.xml',
        'views/pages_en.xml',
        'views/pages_seo.xml',
        'views/res_config_settings_views.xml',
        'data/pages.xml',
        'data/seo_pages.xml',
        'data/website_requests.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'odoo_esy_website/static/src/css/website.css',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'auto_install': False,
}

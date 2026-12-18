# -*- coding: utf-8 -*-
{
    'name': 'POS Receipts',
    'version': '19.0.2.0.0',
    'category': 'Point of Sale',
    'summary': 'Custom POS receipt designs, multiple copies per order, and per-section receipts',
    'description': """
POS Receipts (Odoo.Esy)
========================
Let the owner design POS receipts and print several copies of each order,
each copy with its own design:

* Configure any number of receipt copies per Point of Sale.
* Each copy has its own design: customer, section, kitchen or compact.
* Design editor per copy: template (classic, rounded, compact, modern),
  font, font size, header/text/accent colors, paper width (58/80 mm),
  logo/tax/payments toggles and header/footer text — with a live preview
  in the backend that matches the printed receipt.
* Section copies print only the lines of one product category
  (for example a restaurant: one customer invoice for the whole order,
  one invoice for the Mandi section and one for the Meat section).
* Section copies with no lines in the order are skipped automatically.
* A copy can be printed more than once (number of copies).
""",
    'author': 'Odoo.Esy',
    'license': 'LGPL-3',
    'depends': ['point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'views/receipt_copy_views.xml',
        'views/pos_config_views.xml',
    ],
    'assets': {
        # Odoo 19 serves the POS UI from point_of_sale.assets_prod, which
        # includes point_of_sale._assets_pos. Registering under
        # point_of_sale.assets_pos leaves this file out of the served POS
        # bundle, so the print patch never loads. Core POS addons
        # (pos_restaurant, pos_discount, ...) all use _assets_pos.
        'point_of_sale._assets_pos': [
            'esy_pos_receipt/static/src/pos/esy_receipt.js',
            'esy_pos_receipt/static/src/pos/esy_receipt.xml',
            'esy_pos_receipt/static/src/css/esy_receipt.css',
        ],
        # Backend design editor: live-preview widget on the copy form.
        # The receipt CSS is shared so the preview matches the print.
        'web.assets_backend': [
            'esy_pos_receipt/static/src/backend/esy_receipt_preview.js',
            'esy_pos_receipt/static/src/backend/esy_receipt_preview.xml',
            'esy_pos_receipt/static/src/css/esy_receipt.css',
        ],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}

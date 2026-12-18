# -*- coding: utf-8 -*-
{
    'name': 'ESY Electronic Signature',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'Customer signature captured in the office on sale orders and sales contracts, with signer name, date and signed state.',
    'description': """
ESY Electronic Signature
========================

Own code written for Odoo.Esy on Odoo 19 Community.

For sale orders it does NOT add new storage fields: Odoo 19 Community
``sale.order`` already has ``signature`` (Image), ``signed_by`` and
``signed_on`` (used by the customer portal). This module only makes
those fields usable from the backend: a "Customer Signature" section
on the order form, a Confirm Signature button and a Clear Signature
button, plus a computed signed / unsigned state. The quotation PDF
already prints the core signature block.

For general sales contracts (``esy.sale.contract``) there is no core
signature, so this module adds its own fields there:
``esy_signature`` (Image), ``esy_signed_by``, ``esy_signed_on`` and
the same signed / unsigned state and buttons.

This is a simple captured signature (drawn or loaded image, with
signer name and date stored in Odoo). It is NOT a certified digital
signature and NOT an external e-sign service: no cryptographic proof,
no third-party verification.
""",
    'author': 'Odoo.Esy',
    'website': 'https://odoo.esy',
    'license': 'LGPL-3',
    'depends': ['sale', 'esy_sale_contract'],
    'data': [
        'views/sale_order_views.xml',
        'views/esy_sale_contract_views.xml',
    ],
    'demo': [],
    'installable': True,
    'application': False,
    'auto_install': False,
}

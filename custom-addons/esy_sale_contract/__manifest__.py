# -*- coding: utf-8 -*-
{
    'name': 'ESY Sales Contracts',
    'version': '19.0.1.0.0',
    'category': 'Sales/Sales',
    'summary': 'General sales contracts: terms, duration, value and lifecycle, linked to customers, quotations/orders and invoices.',
    'description': """
ESY Sales Contracts
====================

General (non-real-estate) sales contracts for Odoo.Esy.

Why a new addon (see README.md for the full note):
- Odoo 19 Community ``sale`` has no general contract model (recurring
  contracts live in the Enterprise ``sale_subscription`` module, which
  is not part of this Community product).
- The only contract model already in this repo,
  ``real.estate.contract`` (construction_real_estate), is tied to a
  property unit / project and cannot serve general sales.
- The technical model is therefore new, ``esy.sale.contract`` (not
  ``sale.contract``), so it can never collide with the OCA
  ``sale_contract`` module if that is ever installed.

What it provides:
- Contract header: customer (res.partner), salesperson, company
  (multi-company), currency, type, start/end dates, state
  (Draft / Active / Expired / Cancelled).
- Contract lines (the clauses/items): product, description, quantity,
  unit price, computed subtotal; the contract value is the computed
  sum of its lines.
- Terms and conditions (free text) and chatter (mail.thread).
- Link to sale orders / quotations (sale.order.contract_id) and,
  through them, to customer invoices (account.move); invoiced and
  remaining amounts are computed.
- One-click quotation creation from an active contract.
- Daily cron that marks active contracts whose end date has passed
  as Expired.
- Views (list / form / search), a menu under Sales, access rights
  for Salesman (no delete) and Sales Manager (full), and a
  multi-company record rule.
""",
    'author': 'Odoo.Esy',
    'website': 'https://odoo.esy',
    'license': 'LGPL-3',
    'depends': ['sale', 'account', 'mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/sequence.xml',
        'data/cron.xml',
        'views/esy_sale_contract_views.xml',
        'views/sale_order_views.xml',
        'views/res_partner_views.xml',
    ],
    'demo': [],
    'installable': True,
    'application': False,
    'auto_install': False,
}

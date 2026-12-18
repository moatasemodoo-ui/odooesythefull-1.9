# -*- coding: utf-8 -*-
{
    'name': 'ESY Supplier Bill OCR',
    'version': '19.0.1.2.0',
    'category': 'Accounting',
    'summary': 'Read Arabic supplier bills (photo/PDF) with Gemini vision and turn them into reviewed draft vendor bills.',
    'description': """
ESY Supplier Bill OCR
=====================

Own code written for Odoo.Esy on Odoo 19 Community.

Upload a photo or PDF of a supplier bill; the module sends the image
to Google Gemini through the EXISTING esy_ai_assistant client (same
API key and model parameters — no new account, no new secret) and
extracts the vendor, the VAT number, the bill number and date, the
line items (description, barcode, quantity, unit price, tax rate)
and the totals as structured JSON.

Nothing is trusted blindly:

* A human review screen shows the extracted data beside the source
  image, with structural flags (totals that do not reconcile,
  unmatched vendor/products, model-flagged uncertain lines).
* The vendor is matched ONLY by exact VAT or exact name; products
  ONLY by exact barcode or exact name. Creating a new vendor or a
  new product requires an explicit tick by the user — never silent.
* Confirming creates a DRAFT vendor bill (never posted) with the
  source file attached, so the supermarket module's "update prices
  from supplier bill" flow can consume it unchanged.
* With no Gemini key configured, or on any provider error, the user
  gets one clear Arabic error and NO partial bill is created.

Privacy: the uploaded image leaves the server to Google Gemini only
at the moment the user presses "Extract". Nothing else is sent.
""",
    'author': 'Odoo.Esy',
    'website': 'https://odoo.esy',
    'license': 'LGPL-3',
    'depends': ['account', 'esy_ai_assistant'],
    'data': [
        'security/ir.model.access.csv',
        'security/ir_rule.xml',
        'views/esy_bill_ocr_document_views.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}

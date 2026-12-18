# -*- coding: utf-8 -*-
{
    "name": "ESY Approvals",
    "version": "19.0.1.0.0",
    "category": "Productivity",
    "summary": "Multi-level, amount-based approval chains for payments, purchase orders, discounts and payment requests.",
    "description": """
ESY Approvals
=============

Configurable multi-level approval engine:

- **Categories** per document scope: supplier/customer payments
  (``account.payment``), purchase orders, sale-order discounts and
  the built-in **payment request** document. Any other model can use
  the *Generic* scope and be gated manually through its request.
- **Amount tiers**: each category holds an ordered chain of steps
  (a specific user or a whole group); a step only joins the chain
  when the document amount reaches its minimum. Bigger amounts
  automatically need more approvers.
- **Enforcement**: a payment cannot be posted and a purchase order
  cannot be confirmed while a required approval is pending or
  rejected; a sale order whose line discount exceeds the category
  threshold cannot be confirmed either.
- Approvers get an activity and a chatter notification; rejection
  requires a reason and is recorded on the request.
""",
    "author": "Odoo.Esy",
    "website": "https://odoo.esy",
    "license": "LGPL-3",
    "depends": ["base", "mail", "account", "purchase", "sale"],
    "data": [
        "security/ir.model.access.csv",
        "data/sequence.xml",
        "wizard/reject_wizard_views.xml",
        "views/approval_category_views.xml",
        "views/approval_request_views.xml",
        "views/payment_request_views.xml",
        "views/document_views.xml",
        "views/menus.xml",
    ],
    "installable": True,
    "application": True,
    "auto_install": False,
}

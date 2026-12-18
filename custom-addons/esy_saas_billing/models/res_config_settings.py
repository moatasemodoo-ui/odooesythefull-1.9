# -*- coding: utf-8 -*-
"""Billing parameters, editable as settings.

Every field here is a thin view over an ir.config_parameter — the
parameters are the single source of truth (the billing run reads
them directly), and they ship EMPTY: prices are the owner's
decision, taken whenever he is ready, with no code change.
"""
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    esy_billing_price_basic = fields.Float(
        string="Price — Basic (per period)",
        config_parameter="esy_saas_billing.price_basic",
        help="Leave empty / 0 while the price is undecided: no "
             "invoice is generated for Basic subscriptions, and the "
             "gap is logged on each subscription.")
    esy_billing_price_commercial = fields.Float(
        string="Price — Commercial (per period)",
        config_parameter="esy_saas_billing.price_commercial")
    esy_billing_price_full = fields.Float(
        string="Price — Full (per period)",
        config_parameter="esy_saas_billing.price_full")
    esy_billing_currency = fields.Char(
        string="Billing currency (code)",
        config_parameter="esy_saas_billing.currency",
        help="Currency code for subscription invoices (e.g. USD). "
             "Empty = the provider company's own currency.")
    esy_billing_grace_days = fields.Integer(
        string="Payment grace (days)", default=7,
        config_parameter="esy_saas_billing.grace_days",
        help="Days after an invoice's due date before non-payment "
             "escalates (the tenant's expiry is pulled back to the "
             "paid-through date and the agent's ladder engages).")

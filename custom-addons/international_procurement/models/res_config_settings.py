from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    international_tender_minimum_quotes = fields.Integer(
        string='Minimum Supplier Quotes', config_parameter='international_procurement.minimum_quotes', default=3,
    )
    international_lc_review_threshold = fields.Float(
        string='LC Review Threshold', config_parameter='international_procurement.lc_review_threshold', default=0.0,
    )
    international_guarantee_reminder_days = fields.Integer(
        string='Guarantee Expiry Reminder (Days)', config_parameter='international_procurement.guarantee_reminder_days', default=30,
    )

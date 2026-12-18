from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    travel_default_deposit_percent = fields.Float(
        string='Default Booking Deposit (%)',
        config_parameter='travel_tourism.default_deposit_percent', default=20.0,
    )
    travel_min_passport_validity_months = fields.Integer(
        string='Minimum Passport Validity (Months)',
        config_parameter='travel_tourism.passport_validity_months', default=6,
    )
    travel_remind_visa_expiry_days = fields.Integer(
        string='Visa Expiry Reminder (Days)',
        config_parameter='travel_tourism.visa_expiry_reminder_days', default=60,
    )

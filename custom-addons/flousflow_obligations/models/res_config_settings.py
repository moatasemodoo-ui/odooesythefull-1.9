from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    flousflow_obligations_whatsapp_webhook_url = fields.Char(
        string='WhatsApp Webhook URL', config_parameter='flousflow_obligations.whatsapp_webhook_url',
        help='HTTPS endpoint that accepts JSON fields: to, message, company and reference.')
    flousflow_obligations_whatsapp_webhook_token = fields.Char(
        string='WhatsApp Webhook Token', config_parameter='flousflow_obligations.whatsapp_webhook_token')

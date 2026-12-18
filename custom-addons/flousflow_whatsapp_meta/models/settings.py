from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    whatsapp_meta_app_id = fields.Char(
        string="Meta App ID",
        config_parameter="flousflow_whatsapp_meta.app_id",
        groups="base.group_system",
    )
    whatsapp_meta_app_secret = fields.Char(
        string="Meta App Secret",
        config_parameter="flousflow_whatsapp_meta.app_secret",
        groups="base.group_system",
    )
    whatsapp_meta_verify_token = fields.Char(
        string="Webhook Verify Token",
        config_parameter="flousflow_whatsapp_meta.verify_token",
        groups="base.group_system",
    )
    whatsapp_meta_configuration_id = fields.Char(
        string="Embedded Signup Configuration ID",
        config_parameter="flousflow_whatsapp_meta.configuration_id",
        groups="base.group_system",
    )
    whatsapp_meta_graph_version = fields.Char(
        string="Graph API Version",
        config_parameter="flousflow_whatsapp_meta.graph_version",
        default="v27.0",
        groups="base.group_system",
    )

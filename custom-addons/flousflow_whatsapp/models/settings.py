from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    # Phase 5: the whatsapp_connector_url field was REMOVED. No code in
    # this module ever read flousflow_whatsapp.connector_url: the
    # direction is the opposite of what the field suggested. The
    # external Baileys connector calls Odoo (this module's signed API
    # at /flousflow/whatsapp/v1/*); Odoo never calls the connector, and
    # the connector has no listening port 3100 to call. The Odoo address
    # the connector needs is configured on the connector side from
    # Odoo's web.base.url, not here. A stale
    # flousflow_whatsapp.connector_url value may remain in
    # ir.config_parameter on upgraded databases; it is ignored and can
    # be deleted manually.
    whatsapp_attachment_global_cap_mb = fields.Integer(
        string="WhatsApp Global Attachment Cap (MB)",
        config_parameter="flousflow_whatsapp.attachment_global_cap_mb",
        default=10,
    )

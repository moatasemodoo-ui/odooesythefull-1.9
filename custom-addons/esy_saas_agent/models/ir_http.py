# -*- coding: utf-8 -*-
from odoo import models


class IrHttp(models.AbstractModel):
    _inherit = "ir.http"

    def session_info(self):
        info = super().session_info()
        # «باقتي» must land on this module's subscription page inside
        # tenant databases, whatever portal_url parameter the brand
        # module was left with. Control/local databases (no
        # esy_saas.state) keep the owner-set address untouched.
        if self.env["ir.config_parameter"].sudo().get_param(
                "esy_saas.state"):
            info["odoo_esy_portal_url"] = "/my/package"
        return info

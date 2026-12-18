import re

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class FlousflowWhatsappNumber(models.Model):
    _inherit = "flousflow.whatsapp.number"

    meta_phone_number_id = fields.Char(
        string="Meta Phone Number ID", index=True, copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )
    meta_waba_id = fields.Char(
        string="WhatsApp Business Account ID", index=True, copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )
    meta_business_id = fields.Char(
        string="Meta Business Portfolio ID", copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )
    meta_access_token = fields.Char(
        string="Meta Access Token", copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
        help="Sensitive credential. Visible only to WhatsApp administrators. Do not share it.",
    )
    meta_display_phone_number = fields.Char(
        string="Meta Display Phone Number", readonly=True, copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )
    meta_verified_name = fields.Char(
        string="Meta Verified Name", readonly=True, copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )
    meta_connection_state = fields.Selection(
        [("not_configured", "Not Configured"), ("connected", "Connected"), ("error", "Error")],
        string="Meta Connection", default="not_configured", readonly=True, copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )
    meta_last_error = fields.Text(
        string="Last Meta Error", readonly=True, copy=False,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )

    def action_open_embedded_signup(self):
        """Open the Meta Embedded Signup client action.

        Admin-only: get_embedded_signup_settings enforces the same
        check server-side, so a non-admin who calls the action
        directly still cannot read the Meta App ID / Configuration ID.
        The JavaScript action loads the Meta SDK, runs FB.login with
        the configured Embedded Signup Configuration ID, and calls
        complete_embedded_signup with the authorization code plus the
        WABA / Phone Number IDs reported by Meta's sessionInfoListener.
        """
        self.ensure_one()
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only an Odoo administrator can connect a WhatsApp account."))
        return {
            "type": "ir.actions.client",
            "tag": "flousflow_whatsapp_meta.embedded_signup",
            "name": _("Connect WhatsApp via Meta"),
            "params": {"number_id": self.id},
        }

    def action_test_meta_connection(self):
        for number in self:
            if not number.meta_phone_number_id or not number.meta_access_token:
                raise UserError(_("Enter the Meta Phone Number ID and Access Token first."))
            try:
                data = self.env["flousflow.whatsapp.meta.api"]._graph_request(
                    number, "GET", number.meta_phone_number_id,
                    params={"fields": "id,display_phone_number,verified_name"},
                )
            except Exception as exc:
                number.sudo().write({
                    "meta_connection_state": "error",
                    "meta_last_error": str(exc)[:1000],
                })
                raise UserError(_("Meta connection test failed: %s", str(exc))) from exc
            number.sudo().write({
                "meta_connection_state": "connected",
                "meta_display_phone_number": data.get("display_phone_number") or number.phone_number,
                "meta_verified_name": data.get("verified_name") or False,
                "meta_last_error": False,
            })
        return True

    def action_clear_meta_credentials(self):
        for number in self:
            number.write({
                "meta_phone_number_id": False,
                "meta_waba_id": False,
                "meta_business_id": False,
                "meta_access_token": False,
                "meta_display_phone_number": False,
                "meta_verified_name": False,
                "meta_connection_state": "not_configured",
                "meta_last_error": False,
            })
        return True

    @api.constrains("meta_phone_number_id")
    def _check_meta_phone_number_id(self):
        for number in self:
            if number.meta_phone_number_id and not re.fullmatch(r"[0-9]{5,30}", number.meta_phone_number_id):
                raise ValidationError(_("Meta Phone Number ID must contain digits only."))

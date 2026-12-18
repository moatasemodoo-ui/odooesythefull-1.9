# Meta Embedded Signup helper (Phase 5).
#
# The signup FLOW is re-implemented here from scratch for
# flousflow_whatsapp_meta: exchange the Meta authorization code for a
# token, read the phone number, verify the Odoo base URL is public
# HTTPS, store the credentials on the matching
# flousflow.whatsapp.number, subscribe the WABA to the Meta webhook.
# The idea/steps follow the reference implementation in
# mohammed_whatsapp_community (mwc.whatsapp.config.complete_embedded_signup,
# licence OPL-1). No code was copied from it: this file is written in
# this addon's own style (urllib, like meta_api.py, instead of
# requests; settings read from this addon's res.config.settings
# parameters; credentials land on flousflow.whatsapp.number, not on
# mwc.whatsapp.account; the webhook URL is this addon's
# /flousflow/whatsapp/meta/webhook).
#
# The flow needs a number to already exist in Odoo: a number cannot be
# created here because flousflow.whatsapp.number requires a primary
# team, which only an admin can choose. The admin creates the number
# (or it already exists from a previous attempt) and this helper links
# the Meta credentials to it, matched by Meta Phone Number ID first,
# then by display phone number.
#
# Cloud / on-prem note (owner brief 3): Meta requires a public HTTPS
# base URL before webhooks can be subscribed, so embedded signup only
# completes on a deployment that is reachable from the internet. A
# purely local server without a public address is rejected with a
# clear message instead of failing later at webhook time.

import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from urllib.parse import urlparse

from odoo import _, api, models
from odoo.exceptions import AccessError, UserError


class FlousflowWhatsappMetaEmbeddedSignup(models.AbstractModel):
    _name = "flousflow.whatsapp.meta.embedded.signup"
    _description = "Meta Embedded Signup helper for FlousFlow WhatsApp"

    @api.model
    def _meta_settings(self):
        params = self.env["ir.config_parameter"].sudo()
        version = (
            params.get_param("flousflow_whatsapp_meta.graph_version", "v27.0") or "v27.0"
        ).strip()
        if not version.startswith("v"):
            version = "v" + version
        return {
            "app_id": params.get_param("flousflow_whatsapp_meta.app_id") or "",
            "app_secret": params.get_param("flousflow_whatsapp_meta.app_secret") or "",
            "configuration_id": (
                params.get_param("flousflow_whatsapp_meta.configuration_id") or ""
            ),
            "verify_token": params.get_param("flousflow_whatsapp_meta.verify_token") or "",
            "graph_version": version,
        }

    @api.model
    def get_embedded_signup_settings(self):
        """Settings the Embedded Signup JavaScript SDK needs.

        Admin-only: the app id and configuration id are the product
        owner's Meta app, not per-user data.
        """
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only an Odoo administrator can connect a WhatsApp account."))
        settings = self._meta_settings()
        if not settings["app_id"] or not settings["configuration_id"]:
            raise UserError(
                _(
                    "The product owner must configure Meta App ID and "
                    "Embedded Signup Configuration ID first."
                )
            )
        return {
            "app_id": settings["app_id"],
            "config_id": settings["configuration_id"],
            "solution_id": False,
            "graph_api_version": settings["graph_version"],
        }

    @api.model
    def _graph_call(self, version, method, path, token=None, params=None, payload=None):
        url = "https://graph.facebook.com/%s/%s" % (version, path.lstrip("/"))
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {}
        data = None
        if token:
            headers["Authorization"] = "Bearer %s" % token
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read().decode("utf-8", errors="replace"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                detail = {}
            message = detail.get("error", {}).get("message") or "Meta request failed."
            raise UserError(_("Meta request failed: %s") % message) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise UserError(_("Could not reach Meta: %s") % str(exc)) from exc

    @api.model
    def _find_number_for_signup(self, phone_number_id, display_phone_number):
        Number = self.env["flousflow.whatsapp.number"].sudo()
        number = Number.search([("meta_phone_number_id", "=", phone_number_id)], limit=1)
        if number:
            return number
        if display_phone_number:
            digits = "".join(ch for ch in display_phone_number if ch.isdigit())
            if digits:
                number = Number.search(
                    [("phone_normalized", "=", "+" + digits)], limit=1
                )
                if number:
                    return number
        return False

    @api.model
    def complete_embedded_signup(self, code, waba_id, phone_number_id):
        if not self.env.user.has_group("base.group_system"):
            raise AccessError(_("Only an Odoo administrator can complete WhatsApp account setup."))
        code = str(code or "").strip()
        waba_id = str(waba_id or "").strip()
        phone_number_id = str(phone_number_id or "").strip()
        if not code or not waba_id or not phone_number_id:
            raise UserError(
                _(
                    "Meta did not return the authorization code, "
                    "WhatsApp Business Account ID, and Phone Number ID."
                )
            )
        settings = self._meta_settings()
        if not settings["app_id"] or not settings["app_secret"]:
            raise UserError(
                _(
                    "The Meta App ID and App Secret have not been "
                    "configured by the product provider."
                )
            )
        version = settings["graph_version"]

        token_data = self._graph_call(
            version,
            "GET",
            "oauth/access_token",
            params={
                "client_id": settings["app_id"],
                "client_secret": settings["app_secret"],
                "code": code,
            },
        )
        access_token = token_data.get("access_token")
        if not access_token:
            raise UserError(_("Meta could not exchange the signup code for an access token."))

        phone_data = self._graph_call(
            version,
            "GET",
            phone_number_id,
            token=access_token,
            params={"fields": "display_phone_number,verified_name"},
        )

        base_url = (
            self.env["ir.config_parameter"].sudo().get_param("web.base.url", "").rstrip("/")
        )
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.hostname in (
            "localhost",
            "127.0.0.1",
        ):
            raise UserError(
                _(
                    "Odoo must have a public HTTPS address before "
                    "WhatsApp webhooks can be connected."
                )
            )
        verify_token = settings["verify_token"] or secrets.token_urlsafe(32)
        if not settings["verify_token"]:
            self.env["ir.config_parameter"].sudo().set_param(
                "flousflow_whatsapp_meta.verify_token", verify_token
            )
        callback_url = base_url + "/flousflow/whatsapp/meta/webhook"

        number = self._find_number_for_signup(
            phone_number_id, phone_data.get("display_phone_number")
        )
        if not number:
            raise UserError(
                _(
                    "Create the WhatsApp number in Odoo first (Configuration "
                    "> Numbers) and enter its Meta Phone Number ID, then "
                    "complete the signup again."
                )
            )
        values = {
            "meta_waba_id": waba_id,
            "meta_phone_number_id": phone_number_id,
            "meta_access_token": access_token,
            "meta_display_phone_number": phone_data.get("display_phone_number") or False,
            "meta_verified_name": phone_data.get("verified_name") or False,
            "meta_connection_state": "error",
            "meta_last_error": False,
        }
        number.write(values)

        subscribed = self._graph_call(
            version,
            "POST",
            "%s/subscribed_apps" % waba_id,
            token=access_token,
            payload={
                "override_callback_uri": callback_url,
                "verify_token": verify_token,
            },
        )
        if not subscribed.get("success"):
            number.write(
                {
                    "meta_connection_state": "error",
                    "meta_last_error": _(
                        "WhatsApp account was found but webhook subscription failed."
                    ),
                }
            )
            raise UserError(
                _(
                    "WhatsApp account was found but webhook subscription failed."
                )
            )
        number.write(
            {
                "meta_connection_state": "connected",
                "meta_last_error": False,
            }
        )
        return {
            "success": True,
            "phone_number": phone_data.get("display_phone_number") or "",
            "number_id": number.id,
        }

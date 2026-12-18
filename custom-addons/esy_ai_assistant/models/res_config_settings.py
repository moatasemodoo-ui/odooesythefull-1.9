# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

from ..services.gemini_client import DEFAULT_MODEL, GeminiClient


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    esy_ai_assistant_api_key = fields.Char(
        string="Gemini API Key",
        config_parameter="esy_ai_assistant.gemini_api_key",
        help="Free API key from Google AI Studio (https://aistudio.google.com). "
        "It is stored in the system parameters and is never shown in the chat.",
    )
    esy_ai_assistant_model = fields.Char(
        string="Gemini Model",
        config_parameter="esy_ai_assistant.gemini_model",
        default=DEFAULT_MODEL,
        help="Gemini model name, e.g. gemini-3-flash-preview.",
    )

    # -- Daily WhatsApp summary (19.0.2.0.0) --------------------------
    # Ships DISABLED and with NO recipient: nothing is ever sent until
    # an administrator enables the feature AND types the manager's
    # number here. The number is read from this parameter only.
    esy_ai_assistant_daily_summary_enabled = fields.Boolean(
        string="Daily WhatsApp Summary",
        config_parameter="esy_ai_assistant.daily_summary_enabled",
        default=False,
        help="Send the manager one WhatsApp message every morning with "
        "yesterday's sales, journal balances, top debts and low-stock "
        "alerts, composed from the assistant's live data tools.",
    )
    esy_ai_assistant_daily_summary_number = fields.Char(
        string="Manager WhatsApp Number",
        config_parameter="esy_ai_assistant.daily_summary_number",
        help="The manager's own WhatsApp number in international format, "
        "e.g. +967700000000. The summary is sent ONLY to this number. "
        "Leave empty to send nothing.",
    )
    esy_ai_assistant_daily_summary_hour = fields.Float(
        string="Summary Time",
        config_parameter="esy_ai_assistant.daily_summary_hour",
        default=7.0,
        help="Time of day the summary is sent, in your timezone "
        "(e.g. 7.5 means 07:30).",
    )

    # ------------------------------------------------------------------
    # Persistence fix (19.0.1.0.3)
    #
    # Odoo writes ``config_parameter`` fields to ``ir.config_parameter``
    # ONLY inside ``execute()``, which runs only from the standard
    # Settings app's save flow. This module's own Settings menu opens a
    # dedicated act_window form for ``res.config.settings``; a plain
    # form save there stores only the transient record, so the API key
    # was silently lost (the Test Connection button read the transient
    # value and worked, while the chat controller read the never-written
    # parameter and reported "no key"). Persisting the two parameters on
    # every create/write makes BOTH entry points behave identically.
    # ------------------------------------------------------------------
    _ESY_PARAM_FIELDS = (
        "esy_ai_assistant_api_key",
        "esy_ai_assistant_model",
        "esy_ai_assistant_daily_summary_enabled",
        "esy_ai_assistant_daily_summary_number",
        "esy_ai_assistant_daily_summary_hour",
    )

    def _esy_persist_params(self):
        """Write the module parameters to ir.config_parameter now."""
        params = self.env["ir.config_parameter"].sudo()
        for rec in self:
            params.set_param(
                "esy_ai_assistant.gemini_api_key",
                (rec.esy_ai_assistant_api_key or "").strip(),
            )
            params.set_param(
                "esy_ai_assistant.gemini_model",
                (rec.esy_ai_assistant_model or "").strip() or DEFAULT_MODEL,
            )
            params.set_param(
                "esy_ai_assistant.daily_summary_enabled",
                "True" if rec.esy_ai_assistant_daily_summary_enabled else "False",
            )
            params.set_param(
                "esy_ai_assistant.daily_summary_number",
                (rec.esy_ai_assistant_daily_summary_number or "").strip(),
            )
            params.set_param(
                "esy_ai_assistant.daily_summary_hour",
                repr(rec.esy_ai_assistant_daily_summary_hour or 0.0),
            )
        # Keep the cron's next call on the configured hour.
        self.env["esy.ai.summary.log"].reschedule_cron()

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        # Persist only for records whose creation actually carries one
        # of this module's fields (a bare programmatic create by
        # another flow must not rewrite the parameters from whatever
        # defaults happen to load at that instant).
        touched = records.browse(
            [
                record.id
                for record, vals in zip(records, vals_list)
                if any(field in vals for field in self._ESY_PARAM_FIELDS)
            ]
        )
        if touched:
            touched._esy_persist_params()
        return records

    def write(self, vals):
        result = super().write(vals)
        if any(field in vals for field in self._ESY_PARAM_FIELDS):
            self._esy_persist_params()
        return result

    def action_esy_ai_assistant_test_connection(self):
        """Call Gemini with a tiny prompt and report success / failure."""
        self.ensure_one()
        api_key = (self.esy_ai_assistant_api_key or "").strip()
        model = (self.esy_ai_assistant_model or DEFAULT_MODEL).strip()
        if not api_key:
            raise UserError(_("Please enter the Gemini API key first."))
        client = GeminiClient(api_key=api_key, model=model)
        ok, message = client.test_connection()
        if not ok:
            raise UserError(_("Connection test failed: %s") % message)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("AI Assistant"),
                "message": _("Connection to Gemini works."),
                "type": "success",
                "sticky": False,
            },
        }

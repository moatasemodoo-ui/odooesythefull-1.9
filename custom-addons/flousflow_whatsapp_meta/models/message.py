from datetime import timedelta

from odoo import api, fields, models


class FlousflowWhatsappMetaOutbox(models.Model):
    _inherit = "flousflow.whatsapp.message"

    # Raw {{n}} values of an approved template message, as a JSON list
    # of text values, in variable order. Written by
    # flousflow.whatsapp.meta.api.queue_template_message so the Meta
    # template call can send the values (Meta needs them separately
    # from the rendered body). Messages queued by the internal
    # template engine have no stored values; their values are
    # reconstructed from the rendered body when possible, and sending
    # fails with a clear error when that is not possible.
    meta_template_values = fields.Text(
        string="Meta Template Values (JSON)",
        copy=False,
        readonly=True,
        groups="flousflow_whatsapp.group_whatsapp_admin",
    )

    @api.model
    def cron_process_meta_outbox(self):
        """Send queued FlousFlow messages through each connected Meta number."""
        Number = self.env["flousflow.whatsapp.number"].sudo()
        numbers = Number.search([
            ("active", "=", True),
            ("allow_outbound", "=", True),
            ("meta_connection_state", "=", "connected"),
            ("meta_phone_number_id", "!=", False),
            ("meta_access_token", "!=", False),
        ])
        api_service = self.env["flousflow.whatsapp.meta.api"]
        processed = 0

        for number in numbers:
            messages = self.sudo().claim_outbox(number, limit=20)
            for message in messages:
                try:
                    external_id = api_service.send_message(message)
                    message.mark_sent(external_id)
                except Exception as exc:  # Odoo cron must record an individual failure and continue.
                    error_code = getattr(exc, "code", "meta_send_error")
                    retry_delay = (
                        timedelta(minutes=5)
                        if getattr(exc, "transient", False)
                        else timedelta(days=3650)
                    )
                    message.mark_failed(
                        str(error_code),
                        str(exc)[:1000],
                        retry_at=fields.Datetime.now() + retry_delay,
                    )
                processed += 1

        return processed

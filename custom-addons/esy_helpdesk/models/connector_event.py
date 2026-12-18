# -*- coding: utf-8 -*-
"""CSAT hook on the existing inbound handler.

``ingest_inbound`` is the single entry point every inbound WhatsApp
message flows through in flousflow_whatsapp. This thin override lets
a bare "1".."5" reply rate the conversation's helpdesk ticket that
is awaiting CSAT. Any failure here is logged and swallowed — rating
capture must never break message ingestion.
"""
import logging

from odoo import models

_logger = logging.getLogger(__name__)


class FlousflowWhatsappConnectorEvent(models.Model):
    _inherit = "flousflow.whatsapp.connector.event"

    def ingest_inbound(self, payload):
        message = super().ingest_inbound(payload)
        try:
            if message and message.direction == "inbound":
                self.env["esy.helpdesk.ticket"].sudo()._handle_csat_reply(message)
        except Exception:  # noqa: BLE001 - never break ingestion
            _logger.exception("CSAT reply handling failed for payload %s", payload)
        return message

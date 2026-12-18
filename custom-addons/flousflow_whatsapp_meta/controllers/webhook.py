import hashlib
import hmac
import json
import re

from odoo import fields, http
from odoo.http import request


class FlousflowWhatsappMetaWebhook(http.Controller):
    @staticmethod
    def _params():
        return request.env["ir.config_parameter"].sudo()

    @http.route(
        "/flousflow/whatsapp/meta/webhook", type="http", auth="public",
        methods=["GET"], csrf=False, save_session=False,
    )
    def verify_webhook(self, **kwargs):
        params = self._params()
        expected = params.get_param("flousflow_whatsapp_meta.verify_token", "")
        mode = request.httprequest.args.get("hub.mode")
        token = request.httprequest.args.get("hub.verify_token")
        challenge = request.httprequest.args.get("hub.challenge")
        if mode == "subscribe" and expected and hmac.compare_digest(token or "", expected):
            return request.make_response(challenge or "", headers=[("Content-Type", "text/plain")])
        return request.make_response("Forbidden", status=403, headers=[("Content-Type", "text/plain")])

    @http.route(
        "/flousflow/whatsapp/meta/webhook", type="http", auth="public",
        methods=["POST"], csrf=False, save_session=False,
    )
    def receive_webhook(self, **kwargs):
        raw = request.httprequest.get_data(cache=True)
        if len(raw) > 16 * 1024 * 1024:
            return request.make_json_response({"error": "payload_too_large"}, status=413)
        app_secret = self._params().get_param("flousflow_whatsapp_meta.app_secret", "")
        signature = request.httprequest.headers.get("X-Hub-Signature-256", "")
        expected = "sha256=" + hmac.new(app_secret.encode(), raw, hashlib.sha256).hexdigest() if app_secret else ""
        if not expected or not hmac.compare_digest(signature, expected):
            return request.make_json_response({"error": "invalid_signature"}, status=401)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return request.make_json_response({"error": "invalid_json"}, status=400)
        if payload.get("object") != "whatsapp_business_account":
            return request.make_json_response({"success": True, "ignored": True})
        Number = request.env["flousflow.whatsapp.number"].sudo()
        Message = request.env["flousflow.whatsapp.message"].sudo()
        event_model = request.env["flousflow.whatsapp.connector.event"].sudo()
        processed = 0
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                if change.get("field") != "messages":
                    continue
                value = change.get("value") or {}
                phone_number_id = str((value.get("metadata") or {}).get("phone_number_id") or "")
                number = Number.search([("meta_phone_number_id", "=", phone_number_id), ("active", "=", True)], limit=1)
                if not number:
                    continue
                contact_names = {}
                for contact in value.get("contacts", []):
                    wa_id = str(contact.get("wa_id") or "")
                    if wa_id:
                        contact_names[wa_id] = ((contact.get("profile") or {}).get("name") or "")
                for item in value.get("messages", []):
                    sender = re.sub(r"\D", "", str(item.get("from") or ""))
                    ext_id = str(item.get("id") or "")
                    if not sender or not ext_id:
                        continue
                    kind = item.get("type") or "text"
                    body = ""
                    media = item.get(kind) if kind in {"image", "document", "audio", "video"} else {}
                    if kind == "text":
                        body = (item.get("text") or {}).get("body") or ""
                    elif isinstance(media, dict):
                        body = media.get("caption") or ("[%s]" % kind)
                    mapped_type = "video" if kind == "video" else kind
                    event_model.ingest_inbound({
                        "number_id": number.id,
                        "source_jid": sender + "@s.whatsapp.net",
                        "external_message_id": ext_id,
                        "customer_phone_normalized": "+" + sender,
                        "customer_name": contact_names.get(sender),
                        "direction": "inbound",
                        "message_type": mapped_type if mapped_type in {"text", "image", "document", "audio", "video"} else "text",
                        "body": body,
                    })
                    processed += 1
                for status_item in value.get("statuses", []):
                    external_id = status_item.get("id")
                    if not external_id:
                        continue
                    message = Message.search([
                        ("number_id", "=", number.id),
                        ("direction", "=", "outbound"),
                        ("external_message_id", "=", external_id),
                    ], limit=1)
                    if not message:
                        continue
                    status = status_item.get("status")
                    if status == "sent":
                        message.mark_sent(external_id)
                    elif status == "delivered":
                        message.mark_delivered()
                    elif status == "read":
                        message.mark_read()
                    elif status == "failed":
                        errors = status_item.get("errors") or []
                        err = errors[0] if errors else {}
                        from datetime import timedelta
                        message.mark_failed(
                            str(err.get("code") or "meta_failed"),
                            err.get("title") or err.get("message") or "Meta reported message failure",
                            retry_at=fields.Datetime.now() + timedelta(days=3650),
                        )
                    processed += 1
        return request.make_json_response({"success": True, "processed": processed})

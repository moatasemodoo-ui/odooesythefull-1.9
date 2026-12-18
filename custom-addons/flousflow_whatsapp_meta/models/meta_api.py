import json
import mimetypes
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class MetaAPIError(Exception):
    def __init__(self, message, code=None, subcode=None, transient=False):
        super().__init__(message)
        self.code = str(code or "meta_api_error")
        self.subcode = subcode
        self.transient = transient


class FlousflowWhatsappMetaAPI(models.AbstractModel):
    _name = "flousflow.whatsapp.meta.api"
    _description = "FlousFlow WhatsApp Meta Cloud API service"

    def _graph_version(self):
        version = self.env["ir.config_parameter"].sudo().get_param(
            "flousflow_whatsapp_meta.graph_version", "v27.0"
        ).strip()
        if not version.startswith("v") or not version[1:].replace(".", "").isdigit():
            raise UserError(_("Invalid Meta Graph API version. Example: v26.0"))
        return version

    def _graph_request(self, number, method, path, params=None, payload=None, raw_body=None, content_type=None):
        if not number.meta_access_token:
            raise MetaAPIError(_("Meta Access Token is not configured."), "missing_token")
        path = str(path).lstrip("/")
        url = "https://graph.facebook.com/%s/%s" % (self._graph_version(), path)
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Authorization": "Bearer %s" % number.meta_access_token}
        data = raw_body
        if payload is not None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        elif content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urllib.request.urlopen(req, timeout=40) as response:
                content = response.read(5 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            content = exc.read(1024 * 1024)
            try:
                result = json.loads(content.decode("utf-8", errors="replace"))
            except Exception:
                result = {}
            error = result.get("error", {}) if isinstance(result, dict) else {}
            message = error.get("message") or "Meta Graph API returned HTTP %s" % exc.code
            code = error.get("code") or exc.code
            raise MetaAPIError(
                message, code=code, subcode=error.get("error_subcode"),
                transient=bool(error.get("is_transient")) or exc.code >= 500,
            ) from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise MetaAPIError(str(exc), "network_error", transient=True) from exc
        try:
            return json.loads(content.decode("utf-8")) if content else {}
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MetaAPIError(_("Meta returned an invalid JSON response."), "invalid_response") from exc

    def _upload_media(self, number, attachment):
        raw = attachment.raw or b""
        if not raw and attachment.datas:
            import base64
            raw = base64.b64decode(attachment.datas)
        if not raw:
            raise MetaAPIError(_("The attachment is empty."), "empty_attachment")
        limit = max(1, min(int(number.attachment_limit_mb or 10), 10)) * 1024 * 1024
        if len(raw) > limit:
            raise MetaAPIError(_("Attachment exceeds the configured size limit."), "attachment_too_large")
        mimetype = (attachment.mimetype or mimetypes.guess_type(attachment.name or "")[0] or "application/octet-stream").lower()
        self.env["flousflow.whatsapp.media.policy"].validate(
            attachment.name, mimetype, len(raw), raw[:65536], number.attachment_limit_mb
        )
        boundary = "----OdooMeta" + secrets.token_hex(16)
        chunks = []
        def field(name, value):
            chunks.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, name, value)).encode())
        field("messaging_product", "whatsapp")
        filename = (attachment.name or "attachment").replace('"', "_").replace("\r", "_").replace("\n", "_")
        chunks.append(("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: %s\r\n\r\n" % (boundary, filename, mimetype)).encode())
        chunks.append(raw)
        chunks.append(("\r\n--%s--\r\n" % boundary).encode())
        result = self._graph_request(
            number, "POST", "%s/media" % number.meta_phone_number_id,
            raw_body=b"".join(chunks), content_type="multipart/form-data; boundary=%s" % boundary,
        )
        if not result.get("id"):
            raise MetaAPIError(_("Meta did not return a media ID."), "media_upload_failed")
        return result["id"]

    def send_message(self, message):
        # Template messages go through the Meta template endpoint, which
        # has no 24-hour customer-service window. Free-form messages
        # still need an open window (checked below).
        if message.message_type == "template" and message.template_id:
            return self.send_template_message(message)
        number = message.number_id
        if not number.meta_phone_number_id or not number.meta_access_token:
            raise MetaAPIError(_("This WhatsApp number has no Meta Cloud API credentials."), "number_not_configured")
        recipient = "".join(ch for ch in (message.conversation_id.customer_phone_normalized or "") if ch.isdigit())
        if not (7 <= len(recipient) <= 15):
            raise MetaAPIError(_("Customer phone number is invalid."), "invalid_recipient")
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
        }
        # WhatsApp free-form messages are only allowed during the 24-hour
        # customer-service window. Outside it the agent must send an
        # approved template (see send_template_message).
        last_inbound = message.conversation_id.waiting_since
        if not last_inbound or (fields.Datetime.now() - last_inbound).total_seconds() > 24 * 60 * 60:
            raise MetaAPIError(
                _("The 24-hour customer-service window is closed. Send an approved Meta template instead of a free-form message."),
                "outside_customer_service_window",
            )
        attachment = message.attachment_id
        if attachment:
            media_id = self._upload_media(number, attachment)
            kind = message.message_type
            if kind not in {"image", "document", "audio"}:
                raise MetaAPIError(_("This attachment type is not supported by the Meta connector."), "unsupported_media")
            if kind == "image":
                payload.update({"type": "image", "image": {"id": media_id}})
            elif kind == "document":
                payload.update({"type": "document", "document": {"id": media_id, "filename": attachment.name or "document"}})
            else:
                if attachment.mimetype == "audio/webm":
                    raise MetaAPIError(_("Meta Cloud API does not accept this WebM audio format."), "unsupported_audio_format")
                payload.update({"type": "audio", "audio": {"id": media_id}})
            if message.body:
                media_key = payload["type"]
                if media_key in {"image", "document"}:
                    payload[media_key]["caption"] = message.body
        else:
            if message.message_type != "text" or not message.body:
                raise MetaAPIError(_("Only text messages can be sent without an attachment in this connector version."), "unsupported_message_type")
            payload.update({"type": "text", "text": {"preview_url": False, "body": message.body}})
        result = self._graph_request(
            number, "POST", "%s/messages" % number.meta_phone_number_id, payload=payload
        )
        messages = result.get("messages") or []
        if not messages or not messages[0].get("id"):
            raise MetaAPIError(_("Meta did not confirm the message ID."), "missing_message_id")
        return messages[0]["id"]

    # --- Approved template sending (Meta Cloud API) ---------------------
    # A template message is sent as type "template" with the template
    # name, language and one text parameter per {{n}} variable, so it
    # works outside the 24-hour customer-service window. The values
    # are read from the message's meta_template_values (JSON list,
    # written by queue_template_message); messages queued by the
    # internal template engine carry only the rendered body, so their
    # values are reconstructed from that body when possible (see
    # _template_values_for_message). If neither source yields values,
    # sending fails with a clear error instead of sending a wrong
    # template to the customer.

    @api.model
    def queue_template_message(self, conversation, template, values=None, attachment=False):
        """Queue an approved template for Meta delivery.

        Renders the body locally (so the inbox shows what was sent),
        stores the raw {{n}} values on the message as JSON, and leaves
        the actual Meta call to the outbox cron, which calls
        send_message -> send_template_message. Returns the queued
        flousflow.whatsapp.message.
        """
        values = ["" if value is None else str(value) for value in (values or [])]
        message = template.send_to_conversation(conversation, values=values, attachment=attachment)
        message.sudo().write({"meta_template_values": json.dumps(values, ensure_ascii=False)})
        return message

    def _template_values_for_message(self, message):
        template = message.template_id
        stored = (message.meta_template_values or "").strip()
        if stored:
            try:
                values = json.loads(stored)
            except (TypeError, ValueError) as exc:
                raise MetaAPIError(
                    _("The stored template values for this message are not valid JSON."),
                    "template_values_invalid",
                ) from exc
            if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
                raise MetaAPIError(
                    _("The stored template values for this message must be a list of text values."),
                    "template_values_invalid",
                )
            return values
        return self._reconstruct_template_values(template, message.body or "")

    def _reconstruct_template_values(self, template, rendered_body):
        """Best-effort recovery of {{n}} values from a rendered body.

        The internal template engine stores only the rendered text
        (e.g. "Hello Ahmed, your order SO001 is ready."), so for
        messages it queued, the values are recovered by matching the
        rendered body against the template's literal segments. This
        fails cleanly (template_values_missing) when a value itself
        contains one of the literal segments, or when the body does
        not match the template at all — in that case the message must
        be re-queued through queue_template_message, which stores the
        values explicitly.
        """
        numbers = template._variable_numbers()
        if not numbers:
            return []
        parts = re.split(r"\{\{\s*\d+\s*\}\}", template.body_text or "")
        pattern = "".join(
            re.escape(parts[i]) + (r"(.*?)" if i < len(numbers) else "")
            for i in range(len(parts))
        )
        match = re.fullmatch(pattern, rendered_body or "", flags=re.DOTALL)
        if not match:
            raise MetaAPIError(
                _(
                    "This template message has no stored template values, "
                    "and its values could not be recovered from the message "
                    "text. Re-send it as a template so the values are stored."
                ),
                "template_values_missing",
            )
        values = [group or "" for group in match.groups()]
        if len(values) != len(numbers):
            raise MetaAPIError(
                _(
                    "This template message has no stored template values, "
                    "and its values could not be recovered from the message "
                    "text. Re-send it as a template so the values are stored."
                ),
                "template_values_missing",
            )
        return values

    def send_template_message(self, message, components=None):
        """Send one queued template message through Meta Cloud API.

        ``components`` (optional) is a list of extra Meta template
        components, e.g. a header image/document or button parameters,
        passed through unchanged after the body component is built.
        Returns the Meta message id (``wamid.…``). Raises MetaAPIError
        with a clear code for: number not configured, invalid
        recipient, template not approved, missing values, or a Meta /
        network failure (see _graph_request).
        """
        number = message.number_id
        template = message.template_id
        if not number.meta_phone_number_id or not number.meta_access_token:
            raise MetaAPIError(_("This WhatsApp number has no Meta Cloud API credentials."), "number_not_configured")
        if not template:
            raise MetaAPIError(_("This message has no WhatsApp template."), "template_missing")
        if template.status != "APPROVED":
            raise MetaAPIError(_("Only an approved WhatsApp template can be sent."), "template_not_approved")
        recipient = "".join(ch for ch in (message.conversation_id.customer_phone_normalized or "") if ch.isdigit())
        if not (7 <= len(recipient) <= 15):
            raise MetaAPIError(_("Customer phone number is invalid."), "invalid_recipient")
        values = self._template_values_for_message(message)
        numbers = template._variable_numbers()
        if len(values) != len(numbers):
            raise MetaAPIError(
                _("This template needs %s value(s), got %s.", len(numbers), len(values)),
                "template_values_missing",
            )
        template_payload = {
            "name": template.name,
            "language": {"code": template.language or "en_US"},
        }
        all_components = []
        if values:
            all_components.append({
                "type": "body",
                "parameters": [{"type": "text", "text": value} for value in values],
            })
        attachment = message.attachment_id
        if attachment:
            # DOCUMENT-header template: upload the PDF once and pass
            # the Meta media id as the header parameter. Meta also
            # accepts a public link; the media id keeps the file
            # private to this WhatsApp account.
            media_id = self._upload_media(number, attachment)
            all_components.append({
                "type": "header",
                "parameters": [{
                    "type": "document",
                    "document": {"id": media_id, "filename": attachment.name or "document"},
                }],
            })
        if components:
            if not isinstance(components, list):
                raise MetaAPIError(_("Template components must be a list."), "template_components_invalid")
            all_components.extend(components)
        if all_components:
            template_payload["components"] = all_components
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": recipient,
            "type": "template",
            "template": template_payload,
        }
        result = self._graph_request(
            number, "POST", "%s/messages" % number.meta_phone_number_id, payload=payload
        )
        messages = result.get("messages") or []
        if not messages or not messages[0].get("id"):
            raise MetaAPIError(_("Meta did not confirm the message ID."), "missing_message_id")
        return messages[0]["id"]

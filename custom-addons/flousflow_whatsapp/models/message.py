import base64
import re

from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError


# Link safety (2026-11-30): inbound WhatsApp content is untrusted. Message
# bodies are always rendered as plain text in the inbox (never linkified,
# never fetched server-side -- there is no link preview / unfurling anywhere
# in this module). These helpers drive the visible warning treatment the
# inbox shows on inbound messages that carry a URL or a risky attachment.
EXTERNAL_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)

# Extensions that must never be trusted from an external sender: executables,
# installers, scripts and active web content. A filename is flagged when ANY
# dot-separated suffix matches, which also catches double extensions such as
# "invoice.pdf.exe" and "invoice.exe.pdf". Ingest already rejects these types
# via the media policy allowlist; this is the render-layer defence in depth
# for records created by any other path.
DANGEROUS_ATTACHMENT_EXTENSIONS = frozenset({
    "apk", "bat", "cmd", "com", "exe", "hta", "htm", "html", "jar", "js",
    "msi", "ps1", "reg", "scr", "sh", "svg", "vbs",
})


def filename_has_dangerous_extension(filename):
    if not filename:
        return False
    basename = str(filename).replace("\\", "/").rsplit("/", 1)[-1]
    parts = basename.split(".")
    if len(parts) < 2:
        return False
    return any(
        part.strip().lower() in DANGEROUS_ATTACHMENT_EXTENSIONS
        for part in parts[1:]
    )


class FlousflowWhatsappMessage(models.Model):
    _name = "flousflow.whatsapp.message"
    _description = "Flous Flow WhatsApp Message"
    _order = "create_date, id"
    _check_company_auto = True

    conversation_id = fields.Many2one(
        "flousflow.whatsapp.conversation", required=True, ondelete="restrict", index=True
    )
    company_id = fields.Many2one(related="conversation_id.company_id", store=True, index=True)
    number_id = fields.Many2one(related="conversation_id.number_id", store=True, index=True)
    direction = fields.Selection(
        [("inbound", "Inbound"), ("outbound", "Outbound")], required=True, index=True
    )
    source = fields.Selection(
        [
            ("customer", "Customer"),
            ("odoo", "Odoo"),
            ("whatsapp_device", "WhatsApp Device"),
        ],
        required=True,
        default="customer",
        index=True,
    )
    message_type = fields.Selection(
        [
            ("text", "Text"), ("image", "Image"), ("document", "Document"),
            ("audio", "Audio"), ("video_metadata", "Video Metadata"),
            ("system", "System"), ("template", "Template"),
        ], required=True, default="text", index=True,
    )
    # Approved template used for this outbound message (Phase 5 internal
    # template engine). Only template messages may be sent outside the
    # 24-hour customer-service window.
    template_id = fields.Many2one(
        "flousflow.whatsapp.template",
        string="WhatsApp Template",
        ondelete="set null",
        index=True,
        copy=False,
    )
    body = fields.Text()
    attachment_id = fields.Many2one("ir.attachment", ondelete="restrict")
    attachment_name = fields.Char(related="attachment_id.name", readonly=True)
    attachment_mimetype = fields.Char(related="attachment_id.mimetype", readonly=True)
    attachment_size = fields.Integer(related="attachment_id.file_size", readonly=True)
    # Link safety (2026-11-30): see EXTERNAL_URL_RE / filename_has_dangerous_extension.
    has_external_url = fields.Boolean(
        string="Contains External Link",
        compute="_compute_link_safety",
        help="The message body contains an external URL. Inbound bodies are "
        "always shown as plain text; this flag drives the warning chip the "
        "inbox displays to agents.",
    )
    attachment_dangerous = fields.Boolean(
        string="Potentially Dangerous Attachment",
        compute="_compute_link_safety",
        help="The attachment filename carries a dangerous extension "
        "(executable/script/active content). Such files are never previewed "
        "inline in the inbox and are flagged to agents.",
    )
    external_message_id = fields.Char(index=True, copy=False)
    client_idempotency_key = fields.Char(index=True, copy=False)
    author_user_id = fields.Many2one("res.users", ondelete="set null", index=True)
    state = fields.Selection(
        [
            ("queued", "Queued"), ("sending", "Sending"), ("sent", "Sent"),
            ("delivered", "Delivered"), ("read", "Read"), ("failed", "Failed"),
            ("received", "Received"),
        ], required=True, index=True,
    )
    error_code = fields.Char(copy=False)
    error_summary = fields.Text(copy=False)
    sent_at = fields.Datetime(copy=False)
    delivered_at = fields.Datetime(copy=False)
    read_at = fields.Datetime(copy=False)
    attempt_count = fields.Integer(default=0, copy=False)
    next_attempt_at = fields.Datetime(index=True, copy=False)

    _external_message_unique = models.Constraint(
        "UNIQUE(number_id, external_message_id)",
        "This external WhatsApp message was already processed.",
    )
    _client_key_unique = models.Constraint(
        "UNIQUE(company_id, client_idempotency_key)",
        "This outbound WhatsApp request was already queued.",
    )

    @api.model
    @api.depends("body", "attachment_id.name")
    def _compute_link_safety(self):
        for message in self:
            message.has_external_url = bool(
                message.body and EXTERNAL_URL_RE.search(message.body)
            )
            message.attachment_dangerous = filename_has_dangerous_extension(
                message.attachment_id.name if message.attachment_id else False
            )

    @api.model_create_multi
    def create(self, vals_list):
        messages = super().create(vals_list)
        # Systray unread badge (19.0.1.9.0): every inbound customer
        # message raises its conversation's team unread counter (see
        # conversation.unread_count). The increment is one atomic SQL
        # UPDATE per conversation, so two connector deliveries landing
        # in the same second can never lose a count, and it bypasses
        # the conversation ORM write path on purpose: the counter is
        # system bookkeeping (like last_message_at), not a user edit,
        # and the creating user (connector sudo, tests, agents) holds
        # no write rights on most conversations.
        inbound_counts = {}
        for message in messages:
            if message.direction == "inbound":
                conversation_id = message.conversation_id.id
                inbound_counts[conversation_id] = (
                    inbound_counts.get(conversation_id, 0) + 1
                )
        if inbound_counts:
            for conversation_id, count in inbound_counts.items():
                self.env.cr.execute(
                    "UPDATE flousflow_whatsapp_conversation "
                    "SET unread_count = COALESCE(unread_count, 0) + %s "
                    "WHERE id = %s",
                    (count, conversation_id),
                )
            self.env["flousflow.whatsapp.conversation"].invalidate_model(
                ["unread_count"]
            )
        return messages

    @api.model
    def queue_outbound(self, payload):
        conversation = self.env["flousflow.whatsapp.conversation"].browse(
            payload.get("conversation_id")
        ).exists()
        if not conversation:
            raise ValidationError(_("The WhatsApp conversation no longer exists."))
        self.env.cr.execute(
            "SELECT id FROM flousflow_whatsapp_conversation WHERE id = %s FOR UPDATE",
            [conversation.id],
        )
        conversation.invalidate_recordset(["assigned_user_id", "state", "lock_ids"])
        if not conversation.number_id.allow_outbound:
            raise AccessError(_("Outbound WhatsApp messages are disabled for this number."))
        if not conversation.number_id.user_can_access(self.env.user):
            raise AccessError(_("You are not allowed to use this WhatsApp number."))
        if conversation.assigned_user_id != self.env.user:
            raise AccessError(_("Only the assigned agent can send in this conversation."))
        active_lock = conversation.lock_ids.filtered(
            lambda lock: not lock.released_at and lock.expires_at > fields.Datetime.now()
        )
        if not active_lock or active_lock.owner_user_id != self.env.user:
            raise AccessError(_("Open the composer and acquire the conversation lock before sending."))
        # Phase 5: 24-hour customer-service window. A free-form message
        # may only be queued while the window opened by the customer's
        # last inbound message is still open; outside it the agent must
        # send an approved template (template_id in the payload, or the
        # template engine's send_to_conversation). When the conversation
        # never received an inbound message, no window exists to check
        # and the message is allowed: an agent-initiated first contact
        # cannot be verified from Odoo alone. That gap is documented in
        # logs/phase5.md as a Phase 6 follow-up.
        template = False
        template_id = payload.get("template_id")
        if template_id:
            template = self.env["flousflow.whatsapp.template"].browse(template_id).exists()
            if not template or template.status != "APPROVED":
                raise ValidationError(_("Only an approved WhatsApp template can be sent."))
        elif conversation.last_inbound_at and not conversation.is_within_service_window():
            raise ValidationError(
                _(
                    "The 24-hour customer-service window is closed. "
                    "Send an approved WhatsApp template instead of a free-form message."
                )
            )
        key = payload.get("client_idempotency_key")
        if not key:
            raise ValidationError(_("An outbound idempotency key is required."))
        existing = self.sudo().search(
            [("company_id", "=", conversation.company_id.id), ("client_idempotency_key", "=", key)],
            limit=1,
        )
        if existing:
            return existing
        attachment = False
        content = payload.get("content")
        mimetype = payload.get("mimetype")
        filename = payload.get("filename")
        if content is not None:
            raw = base64.b64decode(content) if isinstance(content, str) else bytes(content)
            self.env["flousflow.whatsapp.media.policy"].validate(
                filename, mimetype, len(raw), raw[:65536], conversation.number_id.attachment_limit_mb
            )
            attachment = self.env["ir.attachment"].sudo().create(
                {
                    "name": filename or "WhatsApp attachment",
                    "datas": base64.b64encode(raw),
                    "mimetype": mimetype,
                    "res_model": self._name,
                }
            )
        message = self.sudo().create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "template" if template else payload.get("message_type", "text"),
                "body": payload.get("body"),
                "attachment_id": attachment.id if attachment else False,
                "template_id": template.id if template else False,
                "client_idempotency_key": key,
                "author_user_id": self.env.user.id,
                "state": "queued",
                "next_attempt_at": fields.Datetime.now(),
            }
        )
        if attachment:
            attachment.write({"res_id": message.id})
        conversation._notify_realtime("message", message)
        return message

    @api.model
    def inbox_load_messages(self, conversation_id, offset=0, limit=50):
        """One page of a conversation's messages, newest page first.

        Replaces the old client-side ``searchRead(..., limit=200)``:
        the caller passes ``offset`` (messages already shown) and
        gets the next older page, in chronological order within the
        page, so the inbox can grow backwards with "load older
        messages" instead of capping the thread at 200 rows. ``limit``
        is clamped to 1..100 (default 50). The caller must have read
        access on the conversation's number (agents via number
        membership, Executive Viewers company-wide); record rules
        apply on top.
        Returns ``{"messages": [...], "total": N, "offset": O,
        "limit": L, "has_more": bool}``.
        """
        conversation = (
            self.env["flousflow.whatsapp.conversation"].browse(conversation_id).exists()
        )
        if not conversation:
            raise ValidationError(_("The WhatsApp conversation no longer exists."))
        # Read check, not the send gate: agents need number membership,
        # Executive Viewers read company-wide (see ``user_can_view``).
        if not conversation.number_id.user_can_view(self.env.user):
            raise AccessError(_("You are not allowed to use this WhatsApp number."))
        # Systray unread badge (19.0.1.9.0): loading a conversation's
        # messages in the inbox IS the shared team's "seen" act — the
        # inbox calls this method every time a conversation is opened
        # (and only then, apart from paging inside the open thread),
        # so the conversation's unread counter clears here. SQL update
        # like the increment in create(): the user_can_view check
        # above is the gate, and viewers who may read but not write
        # the conversation (Executive Viewers, non-assigned agents)
        # must still clear it.
        if conversation.unread_count:
            self.env.cr.execute(
                "UPDATE flousflow_whatsapp_conversation "
                "SET unread_count = 0 WHERE id = %s",
                (conversation.id,),
            )
            conversation.invalidate_recordset(["unread_count"])
        try:
            limit = int(limit or 50)
        except (TypeError, ValueError):
            limit = 50
        limit = max(1, min(limit, 100))
        try:
            offset = max(0, int(offset or 0))
        except (TypeError, ValueError):
            offset = 0
        domain = [("conversation_id", "=", conversation.id)]
        total = self.search_count(domain)
        rows = self.search(
            domain, offset=offset, limit=limit, order="create_date desc, id desc"
        ).read(
            [
                "direction",
                "source",
                "message_type",
                "body",
                "attachment_id",
                "author_user_id",
                "state",
                "create_date",
                "attachment_name",
                "attachment_mimetype",
                "attachment_size",
                "has_external_url",
                "attachment_dangerous",
            ]
        )
        # Newest-first fetch returns the LATEST page; reverse so the
        # page displays chronologically, as the inbox did before.
        rows.reverse()
        # Link safety (2026-11-30): localized warning labels for INBOUND
        # content only. The body itself stays plain text end to end (the
        # inbox renders it with t-esc and nothing ever fetches the URL);
        # outbound rows keep False so company messages render as before.
        url_warning = _(
            "External link — do not open it unless you trust the sender"
        )
        danger_label = _("Potentially dangerous file")
        for row in rows:
            inbound = row.get("direction") == "inbound"
            row["external_url_warning"] = (
                url_warning if inbound and row.get("has_external_url") else False
            )
            row["attachment_danger_label"] = (
                danger_label
                if inbound and row.get("attachment_dangerous")
                else False
            )
        return {
            "messages": rows,
            "total": total,
            "offset": offset,
            "limit": limit,
            "has_more": offset + len(rows) < total,
        }

    @api.model
    def claim_outbox(self, number, limit=20):
        now = fields.Datetime.now()
        self.flush_model(["number_id", "direction", "state", "next_attempt_at", "create_date"])
        self.env.cr.execute(
            "SELECT id FROM flousflow_whatsapp_message "
            "WHERE direction = 'outbound' AND number_id = %s "
            "AND state IN ('queued', 'failed') "
            "AND (next_attempt_at IS NULL OR next_attempt_at <= %s) "
            "ORDER BY create_date, id FOR UPDATE SKIP LOCKED LIMIT %s",
            [number.id, now, max(1, min(int(limit or 20), 100))],
        )
        messages = self.sudo().browse([row[0] for row in self.env.cr.fetchall()])
        for message in messages:
            message.write({"state": "sending", "attempt_count": message.attempt_count + 1})
        return messages

    def mark_sent(self, external_message_id=None, sent_at=None):
        sent_at = sent_at or fields.Datetime.now()
        for message in self:
            values = {"next_attempt_at": False, "error_code": False, "error_summary": False}
            if message.state not in {"sent", "delivered", "read"}:
                values.update({"state": "sent", "sent_at": sent_at})
            elif not message.sent_at:
                values["sent_at"] = sent_at
            if external_message_id:
                echoed = self.sudo().search([
                    ("id", "!=", message.id),
                    ("number_id", "=", message.number_id.id),
                    ("external_message_id", "=", external_message_id),
                    ("source", "=", "whatsapp_device"),
                ], limit=1)
                if echoed:
                    echoed.unlink()
                values["external_message_id"] = external_message_id
            message.write(values)
            message.conversation_id.sudo()._register_outbound_response(message)
            message.conversation_id.sudo()._notify_realtime("message", message)
        return True

    def mark_delivered(self, delivered_at=None):
        for message in self:
            values = {}
            if message.state != "read":
                values["state"] = "delivered"
            if not message.delivered_at:
                values["delivered_at"] = delivered_at or fields.Datetime.now()
            if values:
                message.write(values)
            message.conversation_id.sudo()._notify_realtime("message", message)
        return True

    def mark_read(self, read_at=None):
        for message in self:
            now = read_at or fields.Datetime.now()
            values = {"state": "read"}
            if not message.delivered_at:
                values["delivered_at"] = now
            if not message.read_at:
                values["read_at"] = now
            message.write(values)
            message.conversation_id.sudo()._notify_realtime("message", message)
        return True

    def mark_failed(self, code, summary, retry_at=None):
        self.write(
            {
                "state": "failed",
                "error_code": (code or "")[:128],
                "error_summary": (summary or "")[:1000],
                "next_attempt_at": retry_at,
            }
        )
        for message in self:
            message.conversation_id.sudo()._notify_realtime("message", message)
        return True

    @api.model
    def cron_fail_stale_outbound(self, now=None):
        """Fail outbound messages that never left the outbox.

        If the external connector service is down, messages stay ``queued`` /
        ``sending`` forever. This cron fails them after a configurable timeout
        and schedules a retry so they are not silently lost.
        """
        now = now or fields.Datetime.now()
        raw = self.env["ir.config_parameter"].sudo().get_param(
            "flousflow_whatsapp.outbound_stale_minutes", "15"
        )
        try:
            minutes = max(1, int(raw))
        except (TypeError, ValueError):
            minutes = 15
        cutoff = now - timedelta(minutes=minutes)
        stale = self.sudo().search(
            [
                ("direction", "=", "outbound"),
                ("state", "in", ["queued", "sending"]),
                ("create_date", "<", cutoff),
            ],
            limit=200,
        )
        for message in stale:
            message.mark_failed(
                "stale_outbound",
                _("Not delivered to the connector within %s minutes.", minutes),
                retry_at=now + timedelta(minutes=5),
            )
        return len(stale)

    def unlink(self):
        if not self.env.su:
            raise AccessError(_("WhatsApp message history cannot be deleted."))
        return super().unlink()

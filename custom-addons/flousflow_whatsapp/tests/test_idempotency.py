import base64

from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestWhatsappIdempotency(WhatsAppCommon):
    def setUp(self):
        super().setUp()
        self.Event = self.env["flousflow.whatsapp.connector.event"]
        self.payload = {
            "number_id": self.number.id, "external_message_id": "wamid-1",
            "customer_phone_normalized": "+201012345678", "message_type": "text", "body": "Hello",
        }

    def test_duplicate_external_message_is_idempotent(self):
        first = self.Event.ingest_inbound(self.payload)
        second = self.Event.ingest_inbound(self.payload)
        self.assertEqual(first, second)
        self.assertEqual(self.env["flousflow.whatsapp.message"].search_count(
            [("external_message_id", "=", "wamid-1")]
        ), 1)

    def test_non_phone_chat_identifiers_are_rejected(self):
        for index, identifier in enumerate(("status", "120363145172827311"), start=1):
            with self.subTest(identifier=identifier), self.assertRaisesRegex(
                ValidationError, "valid customer phone number"
            ):
                self.Event.ingest_inbound(dict(
                    self.payload,
                    external_message_id=f"non-phone-{index}",
                    customer_phone_normalized=identifier,
                ))

    def test_status_story_with_alternate_customer_phone_is_rejected(self):
        with self.assertRaisesRegex(ValidationError, "status stories are not customer messages"):
            self.Event.ingest_inbound(dict(
                self.payload,
                external_message_id="status-with-author-phone",
                source_jid="status@broadcast",
            ))

    def test_inbound_video_keeps_metadata_only(self):
        message = self.Event.ingest_inbound(dict(
            self.payload, external_message_id="wamid-video", message_type="video"
        ))
        self.assertEqual(message.message_type, "video_metadata")
        self.assertFalse(message.attachment_id)

    def test_inbound_image_creates_scoped_attachment(self):
        raw = b"\x89PNG\r\n\x1a\nsmall-image"
        message = self.Event.ingest_inbound(dict(
            self.payload,
            external_message_id="wamid-image",
            message_type="image",
            filename="customer-image.png",
            mimetype="image/png",
            content_base64=base64.b64encode(raw).decode(),
        ))
        self.assertEqual(message.message_type, "image")
        self.assertEqual(message.attachment_id.raw, raw)
        self.assertEqual(message.attachment_id.res_model, message._name)
        self.assertEqual(message.attachment_id.res_id, message.id)

    def test_inbound_disguised_video_is_rejected(self):
        with self.assertRaisesRegex(ValidationError, "Video files are not allowed"):
            self.Event.ingest_inbound(dict(
                self.payload,
                external_message_id="wamid-hidden-video",
                message_type="document",
                filename="invoice.pdf",
                mimetype="application/pdf",
                content_base64=base64.b64encode(b"0000ftypisom").decode(),
            ))

    def test_duplicate_outbound_client_key_returns_same_message(self):
        conversation = self._new_conversation(self.agent, state="open")
        conversation.with_user(self.agent).acquire_write_lock()
        payload = {"conversation_id": conversation.id, "client_idempotency_key": "client-1", "body": "Reply"}
        Message = self.env["flousflow.whatsapp.message"].with_user(self.agent)
        self.assertEqual(Message.queue_outbound(payload), Message.queue_outbound(payload))

    def test_outbox_claim_is_number_scoped_and_single_claim(self):
        conversation = self._new_conversation(self.agent, state="open")
        conversation.with_user(self.agent).acquire_write_lock()
        message = self.env["flousflow.whatsapp.message"].with_user(self.agent).queue_outbound({
            "conversation_id": conversation.id,
            "client_idempotency_key": "claim-once",
            "body": "Queued reply",
        })
        claimed = self.env["flousflow.whatsapp.message"].claim_outbox(self.number, limit=5)
        self.assertEqual(claimed, message)
        self.assertEqual(message.state, "sending")
        self.assertEqual(message.attempt_count, 1)
        self.assertFalse(self.env["flousflow.whatsapp.message"].claim_outbox(self.number, limit=5))

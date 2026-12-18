from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestWhatsappSla(WhatsAppCommon):
    def _inbound(self):
        self._set_presence(self.agent, "online")
        return self.env["flousflow.whatsapp.connector.event"].ingest_inbound({
            "number_id": self.number.id, "external_message_id": "sla-1",
            "customer_phone_normalized": "+201099999999", "message_type": "text", "body": "Need help",
        })

    def test_inbound_starts_first_response_sla(self):
        conversation = self._inbound().conversation_id
        self.assertEqual(conversation.response_due_at, conversation.first_customer_message_at + timedelta(minutes=5))

    def test_first_outbound_stops_first_response_sla(self):
        conversation = self._inbound().conversation_id
        conversation.with_user(self.agent).acquire_write_lock()
        outbound = self.env["flousflow.whatsapp.message"].with_user(self.agent).queue_outbound({
            "conversation_id": conversation.id, "client_idempotency_key": "sla-reply", "body": "Handled",
        })
        self.assertFalse(conversation.first_response_at)
        outbound.sudo().mark_sent("wamid-outbound-1")
        self.assertTrue(conversation.first_response_at)
        self.assertFalse(conversation.response_due_at)

    def test_cron_marks_overdue_conversation_breached(self):
        conversation = self._inbound().conversation_id
        now = fields.Datetime.now()
        conversation.response_due_at = now - timedelta(seconds=1)
        updated_count = self.env["flousflow.whatsapp.conversation"].cron_update_sla(now=now)
        self.assertEqual(conversation.sla_state, "breached")
        self.assertEqual(updated_count, 1)
        self.assertEqual(
            self.env["flousflow.whatsapp.conversation"].cron_update_sla(now=now), 0
        )

    def _reply_first(self, conversation):
        conversation.with_user(self.agent).acquire_write_lock()
        outbound = self.env["flousflow.whatsapp.message"].with_user(self.agent).queue_outbound({
            "conversation_id": conversation.id, "client_idempotency_key": "sla-reply-2", "body": "Handled",
        })
        outbound.sudo().mark_sent("wamid-outbound-2")
        self.assertTrue(conversation.first_response_at)
        self.assertFalse(conversation.response_due_at)

    def _second_inbound(self, conversation):
        return self.env["flousflow.whatsapp.connector.event"].ingest_inbound({
            "number_id": self.number.id, "external_message_id": "sla-2",
            "customer_phone_normalized": "+201099999999", "message_type": "text", "body": "Still waiting",
        })

    def test_reply_sla_is_armed_after_first_response(self):
        # Phase 5: a follow-up inbound after the first reply re-arms
        # the deadline with reply_response_minutes (10), not the
        # first-response minutes (5).
        conversation = self._inbound().conversation_id
        self._reply_first(conversation)
        before = fields.Datetime.now()
        self._second_inbound(conversation)
        self.assertTrue(conversation.last_inbound_at)
        self.assertEqual(conversation.sla_state, "ok")
        self.assertGreaterEqual(conversation.response_due_at, before + timedelta(minutes=10))

    def test_cron_marks_late_follow_up_reply_breached(self):
        # Phase 5: the old cron only looked at first_response_at IS
        # NULL rows, so this late follow-up reply was never breached.
        conversation = self._inbound().conversation_id
        self._reply_first(conversation)
        self._second_inbound(conversation)
        now = fields.Datetime.now()
        conversation.response_due_at = now - timedelta(seconds=1)
        updated_count = self.env["flousflow.whatsapp.conversation"].cron_update_sla(now=now)
        self.assertEqual(conversation.sla_state, "breached")
        self.assertEqual(updated_count, 1)

    def test_breached_conversation_escalates_after_escalation_minutes(self):
        # Phase 5: escalation_minutes (15 on the number) now has an
        # effect — a breach older than the escalation delay escalates.
        conversation = self._inbound().conversation_id
        now = fields.Datetime.now()
        conversation.response_due_at = now - timedelta(minutes=16)
        self.env["flousflow.whatsapp.conversation"].cron_update_sla(now=now)
        self.assertEqual(conversation.sla_state, "breached")
        self.assertEqual(conversation.state, "escalated")

    def test_breach_within_escalation_delay_does_not_escalate(self):
        conversation = self._inbound().conversation_id
        now = fields.Datetime.now()
        conversation.response_due_at = now - timedelta(minutes=5)
        self.env["flousflow.whatsapp.conversation"].cron_update_sla(now=now)
        self.assertEqual(conversation.sla_state, "breached")
        self.assertNotEqual(conversation.state, "escalated")

# -*- coding: utf-8 -*-
"""Phase 3B: helpdesk tickets — SLA computation and breach flags,
ticket lifecycle from a WhatsApp conversation, and CSAT both via
the inbound-handler hook (a real ``ingest_inbound`` call) and via
the manual fallback wizard."""
from datetime import timedelta

from odoo import fields
from odoo.tests.common import tagged

from odoo.addons.flousflow_whatsapp.tests.common import WhatsAppCommon


@tagged("post_install", "-at_install")
class TestHelpdesk(WhatsAppCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Ticket = cls.env["esy.helpdesk.ticket"]
        cls.stage_new = cls.env.ref("esy_helpdesk.stage_new")
        cls.stage_done = cls.env.ref("esy_helpdesk.stage_done")
        cls.policy = cls.env.ref("esy_helpdesk.sla_policy_standard")

    def test_sla_deadlines_from_policy(self):
        ticket = self.Ticket.create(
            {"subject": "Urgent issue", "priority": "2"}
        )
        self.assertEqual(ticket.sla_policy_id, self.policy)
        # Urgent line: first response 1h, resolution 8h.
        self.assertAlmostEqual(
            (ticket.first_response_deadline - ticket.create_date).total_seconds(),
            3600,
            delta=60,
        )
        self.assertAlmostEqual(
            (ticket.resolution_deadline - ticket.create_date).total_seconds(),
            8 * 3600,
            delta=60,
        )
        self.assertEqual(ticket.sla_state, "ok")
        self.assertFalse(ticket.sla_resolution_breached)

    def test_sla_breach_flags(self):
        ticket = self.Ticket.create({"subject": "Slow case", "priority": "0"})
        past = fields.Datetime.now() - timedelta(hours=1)
        ticket.write(
            {"first_response_deadline": past, "resolution_deadline": past}
        )
        ticket.invalidate_recordset()
        self.assertTrue(ticket.sla_first_response_breached)
        self.assertTrue(ticket.sla_resolution_breached)
        self.assertEqual(ticket.sla_state, "breached")
        # A late first response stays breached (it WAS late)...
        ticket.action_register_first_response()
        self.assertTrue(ticket.first_response_at)
        ticket.invalidate_recordset()
        self.assertTrue(ticket.sla_first_response_breached)
        # ...while a ticket answered in time is clean.
        on_time = self.Ticket.create({"subject": "Fast case", "priority": "0"})
        on_time.action_register_first_response()
        on_time.invalidate_recordset()
        self.assertFalse(on_time.sla_first_response_breached)

    def test_ticket_lifecycle_from_conversation(self):
        conversation = self._new_conversation()
        action = conversation.action_create_helpdesk_ticket()
        ticket = self.Ticket.browse(action["res_id"])
        self.assertEqual(ticket.conversation_id, conversation)
        self.assertEqual(ticket.team_id, self.team)
        self.assertEqual(ticket.stage_id, self.stage_new)
        self.assertTrue(ticket.name.startswith("HD/"))
        self.assertEqual(conversation.helpdesk_ticket_count, 1)
        # An agent reply on the conversation stamps the ticket too.
        conversation._register_outbound_response(
            self.env["flousflow.whatsapp.message"].sudo().create(
                {
                    "conversation_id": conversation.id,
                    "direction": "outbound",
                    "source": "odoo",
                    "message_type": "text",
                    "body": "On it!",
                    "client_idempotency_key": "helpdesk-test-reply",
                    "state": "queued",
                }
            )
        )
        self.assertTrue(ticket.first_response_at)
        # Closing stamps the closing time.
        ticket.write({"stage_id": self.stage_done.id})
        self.assertTrue(ticket.closed_at)

    def test_csat_via_inbound_hook_and_wizard(self):
        conversation = self._new_conversation()
        conversation.write(
            {"last_inbound_at": fields.Datetime.now()}
        )
        ticket = self.Ticket.create(
            {"subject": "Rate me", "conversation_id": conversation.id}
        )
        ticket.write({"stage_id": self.stage_done.id})
        # Closing queued the rating request through the WhatsApp outbox.
        self.assertEqual(ticket.csat_state, "awaiting")
        request = self.env["flousflow.whatsapp.message"].search(
            [
                ("conversation_id", "=", conversation.id),
                ("direction", "=", "outbound"),
                ("state", "=", "queued"),
            ]
        )
        self.assertEqual(len(request), 1)
        self.assertIn("1", request.body)
        # The customer's "5" reply flows through the real inbound hook.
        self.env["flousflow.whatsapp.connector.event"].ingest_inbound(
            {
                "number_id": self.number.id,
                "external_message_id": "wamid-csat-5",
                "customer_phone_normalized": conversation.customer_phone_normalized,
                "message_type": "text",
                "body": "5",
            }
        )
        ticket.invalidate_recordset()
        self.assertEqual(ticket.csat_state, "received")
        self.assertEqual(ticket.csat_rating, 5)

        # Manual fallback wizard on a ticket without a conversation.
        manual = self.Ticket.create({"subject": "Phone rating"})
        wizard = self.env["esy.helpdesk.csat.wizard"].create(
            {"ticket_id": manual.id, "rating": "4", "comment": "Good"}
        )
        wizard.action_record()
        self.assertEqual(manual.csat_rating, 4)
        self.assertEqual(manual.csat_state, "received")
        self.assertEqual(manual.csat_comment, "Good")

    def test_csat_skipped_outside_service_window(self):
        conversation = self._new_conversation()
        conversation.write(
            {"last_inbound_at": fields.Datetime.now() - timedelta(days=3)}
        )
        ticket = self.Ticket.create(
            {"subject": "Old conversation", "conversation_id": conversation.id}
        )
        ticket.write({"stage_id": self.stage_done.id})
        self.assertEqual(ticket.csat_state, "not_sent")

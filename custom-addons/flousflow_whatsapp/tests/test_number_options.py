from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestNumberOptions(WhatsAppCommon):
    def _ingest(self, phone, external_id):
        self._set_presence(self.agent, "online")
        return self.env["flousflow.whatsapp.connector.event"].ingest_inbound({
            "number_id": self.number.id, "external_message_id": external_id,
            "customer_phone_normalized": phone, "message_type": "text", "body": "Hello",
        })

    def test_auto_lead_created_on_first_inbound(self):
        # Phase 5: create_lead_automatically (number setting) now has
        # an effect. The lead is the shared CRM record, not a separate
        # inbox-only object.
        self.number.create_lead_automatically = True
        message = self._ingest("+201088888881", "auto-lead-1")
        conversation = message.conversation_id
        self.assertTrue(conversation.lead_id)
        self.assertEqual(conversation.lead_id.phone, "+201088888881")
        self.assertEqual(conversation.lead_id.company_id, self.company)

    def test_auto_lead_not_duplicated_on_second_inbound(self):
        self.number.create_lead_automatically = True
        first = self._ingest("+201088888882", "auto-lead-2")
        second = self._ingest("+201088888882", "auto-lead-3")
        self.assertEqual(second.conversation_id, first.conversation_id)
        self.assertEqual(second.conversation_id.lead_id, first.conversation_id.lead_id)
        self.assertEqual(
            self.env["crm.lead"].search_count([("phone", "=", "+201088888882")]), 1
        )

    def test_auto_lead_disabled_by_default(self):
        self.assertFalse(self.number.create_lead_automatically)
        message = self._ingest("+201088888883", "auto-lead-4")
        self.assertFalse(message.conversation_id.lead_id)

    def test_manual_assignment_mode_leaves_conversation_unassigned(self):
        # Phase 5: assignment_mode=manual now has an effect — no
        # automatic routing; an agent must claim the conversation.
        self.number.assignment_mode = "manual"
        message = self._ingest("+201088888884", "manual-assign-1")
        conversation = message.conversation_id
        self.assertFalse(conversation.assigned_user_id)
        self.assertEqual(conversation.state, "unassigned")

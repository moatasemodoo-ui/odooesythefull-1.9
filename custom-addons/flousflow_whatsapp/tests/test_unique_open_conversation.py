from odoo.exceptions import ValidationError
from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestUniqueOpenConversation(WhatsAppCommon):
    def _values(self, phone, **overrides):
        values = {
            "company_id": self.company.id,
            "number_id": self.number.id,
            "team_id": self.team.id,
            "customer_phone_normalized": phone,
            "state": "open",
        }
        values.update(overrides)
        return values

    def test_second_open_conversation_is_rejected(self):
        first = self._new_conversation(self.agent, state="open")
        with self.assertRaises(ValidationError):
            self.Conversation.create(self._values(first.customer_phone_normalized))
        # The first conversation is untouched.
        self.assertEqual(first.state, "open")

    def test_second_open_conversation_rejected_on_write(self):
        first = self._new_conversation(self.agent, state="open")
        second = self._new_conversation(self.agent, state="open")
        with self.assertRaises(ValidationError):
            second.customer_phone_normalized = first.customer_phone_normalized

    def test_new_open_allowed_after_close(self):
        first = self._new_conversation(self.agent, state="open")
        phone = first.customer_phone_normalized
        first.state = "closed"
        second = self.Conversation.create(self._values(phone))
        self.assertTrue(second)
        self.assertEqual(second.state, "open")

    def test_same_phone_on_other_company_number_allowed(self):
        # Multi-company isolation: the same customer phone on another
        # company's number is a different conversation.
        first = self._new_conversation(self.agent, state="open")
        other = self.Conversation.create(
            {
                "company_id": self.other_company.id,
                "number_id": self.other_number.id,
                "team_id": self.other_team.id,
                "customer_phone_normalized": first.customer_phone_normalized,
                "state": "open",
            }
        )
        self.assertTrue(other)
        self.assertEqual(other.company_id, self.other_company)

from odoo import fields
from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestInboxPagination(WhatsAppCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Three conversations with distinct names / phones / message
        # text, so search can tell them apart.
        cls.conversations = []
        for index, (display_name, body) in enumerate(
            [
                ("Ahmed Customer", "I need the invoice for order SO001"),
                ("Sara Merchant", "Please send the quotation again"),
                ("Omar Buyer", "The delivery arrived damaged"),
            ]
        ):
            conversation = cls.Conversation.create(
                {
                    "company_id": cls.company.id,
                    "number_id": cls.number.id,
                    "team_id": cls.team.id,
                    "customer_phone_normalized": "+201177%07d" % (900 + index),
                    "customer_display_name": display_name,
                    "state": "open",
                }
            )
            cls.env["flousflow.whatsapp.message"].sudo().create(
                {
                    "conversation_id": conversation.id,
                    "direction": "inbound",
                    "source": "customer",
                    "message_type": "text",
                    "body": body,
                    "state": "received",
                }
            )
            cls.conversations.append(conversation)

    def test_search_by_customer_name(self):
        result = self.Conversation.inbox_search_conversations(search="Sara")
        self.assertEqual(result["total"], 1)
        self.assertEqual(len(result["conversations"]), 1)
        self.assertEqual(
            result["conversations"][0]["customer_display_name"], "Sara Merchant"
        )
        self.assertFalse(result["has_more"])

    def test_search_by_phone_digits(self):
        result = self.Conversation.inbox_search_conversations(search="11770000901")
        self.assertEqual(result["total"], 1)
        self.assertEqual(
            result["conversations"][0]["customer_display_name"], "Sara Merchant"
        )

    def test_search_by_message_body(self):
        result = self.Conversation.inbox_search_conversations(search="SO001")
        self.assertEqual(result["total"], 1)
        self.assertEqual(
            result["conversations"][0]["customer_display_name"], "Ahmed Customer"
        )

    def test_search_no_match_returns_empty_page(self):
        result = self.Conversation.inbox_search_conversations(search="zzzz-no-such-text")
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["conversations"], [])
        self.assertFalse(result["has_more"])

    def test_conversation_pagination(self):
        first = self.Conversation.inbox_search_conversations(limit=2, offset=0)
        self.assertEqual(first["total"], 3)
        self.assertEqual(len(first["conversations"]), 2)
        self.assertTrue(first["has_more"])
        second = self.Conversation.inbox_search_conversations(limit=2, offset=2)
        self.assertEqual(len(second["conversations"]), 1)
        self.assertFalse(second["has_more"])
        ids = [row["id"] for row in first["conversations"]] + [
            row["id"] for row in second["conversations"]
        ]
        self.assertEqual(len(set(ids)), 3)

    def test_limit_is_clamped(self):
        result = self.Conversation.inbox_search_conversations(limit=5000)
        self.assertEqual(result["limit"], 100)
        result = self.Conversation.inbox_search_conversations(limit=0)
        self.assertEqual(result["limit"], 50)

    def test_message_pagination_returns_latest_page_first(self):
        conversation = self.conversations[0]
        for index in range(5):
            self.env["flousflow.whatsapp.message"].sudo().create(
                {
                    "conversation_id": conversation.id,
                    "direction": "outbound" if index % 2 else "inbound",
                    "source": "odoo" if index % 2 else "customer",
                    "message_type": "text",
                    "body": "Thread message %s" % index,
                    "state": "sent" if index % 2 else "received",
                }
            )
        # 1 seeded inbound + 5 new = 6 messages.
        first = self.env["flousflow.whatsapp.message"].inbox_load_messages(
            conversation.id, limit=2, offset=0
        )
        self.assertEqual(first["total"], 6)
        self.assertEqual(len(first["messages"]), 2)
        self.assertTrue(first["has_more"])
        # The first page is the LATEST two, in chronological order.
        self.assertEqual(first["messages"][0]["body"], "Thread message 3")
        self.assertEqual(first["messages"][1]["body"], "Thread message 4")
        older = self.env["flousflow.whatsapp.message"].inbox_load_messages(
            conversation.id, limit=2, offset=2
        )
        self.assertEqual(older["messages"][0]["body"], "Thread message 1")
        self.assertEqual(older["messages"][1]["body"], "Thread message 2")
        last = self.env["flousflow.whatsapp.message"].inbox_load_messages(
            conversation.id, limit=2, offset=4
        )
        self.assertEqual(len(last["messages"]), 2)
        self.assertFalse(last["has_more"])

    def test_message_pagination_rejects_unknown_conversation(self):
        with self.assertRaises(Exception):
            self.env["flousflow.whatsapp.message"].inbox_load_messages(999999999)

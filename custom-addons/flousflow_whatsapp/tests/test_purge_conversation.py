from psycopg2 import IntegrityError

from odoo import Command
from odoo.exceptions import AccessError, ValidationError
from odoo.tools import mute_logger

from .common import WhatsAppCommon


class TestPurgeConversation(WhatsAppCommon):
    """Guarded permanent delete (19.0.1.8.0).

    Message history is audit-protected: no group holds a plain unlink
    right on messages and message.conversation_id is ondelete=restrict.
    The ONLY erase path is conversation.action_purge_permanent, gated
    on group_whatsapp_admin, behind a confirmation wizard, with an
    immutable audit event written first.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        admin_group = cls.env.ref("flousflow_whatsapp.group_whatsapp_admin")
        supervisor_group = cls.env.ref(
            "flousflow_whatsapp.group_whatsapp_supervisor"
        )
        cls.wa_admin = cls.env["res.users"].create(
            {
                "name": "WhatsApp Administrator",
                "login": "whatsapp-admin-purge-test",
                "company_id": cls.company.id,
                "company_ids": [Command.set([cls.company.id])],
                "group_ids": [Command.set([admin_group.id])],
            }
        )
        cls.supervisor = cls.env["res.users"].create(
            {
                "name": "WhatsApp Supervisor",
                "login": "whatsapp-supervisor-purge-test",
                "company_id": cls.company.id,
                "company_ids": [Command.set([cls.company.id])],
                "group_ids": [Command.set([supervisor_group.id])],
            }
        )
        cls.team.supervisor_ids = [Command.set([cls.supervisor.id])]
        cls.Message = cls.env["flousflow.whatsapp.message"]
        cls.AuditEvent = cls.env["flousflow.whatsapp.audit.event"]

    def _conversation_with_messages(self, count=3, with_partner=True):
        partner = False
        if with_partner:
            partner = self.env["res.partner"].create(
                {"name": "Purge Customer %s" % self._testMethodName}
            )
        conversation = self._new_conversation()
        if partner:
            conversation.partner_id = partner
        messages = self.Message
        for index in range(count):
            messages |= self.Message.create(
                {
                    "conversation_id": conversation.id,
                    "direction": "inbound" if index % 2 == 0 else "outbound",
                    "source": "customer" if index % 2 == 0 else "odoo",
                    "message_type": "text",
                    "body": "purge test message %s" % index,
                    "state": "received" if index % 2 == 0 else "sent",
                }
            )
        return conversation, messages, partner

    def test_admin_purges_conversation_with_messages(self):
        conversation, messages, _partner = self._conversation_with_messages(3)
        # One message carries an attachment filed under the message
        # model, exactly as queue_outbound / ingest create them.
        attachment = self.env["ir.attachment"].create(
            {
                "name": "purge-proof.txt",
                "datas": "aGVsbG8=",  # "hello"
                "res_model": "flousflow.whatsapp.message",
                "res_id": messages[0].id,
            }
        )
        messages[0].attachment_id = attachment
        conversation_id = conversation.id
        conversation_ref = conversation.name
        conversation_phone = conversation.customer_phone_normalized
        message_ids = messages.ids
        attachment_id = attachment.id

        result = conversation.with_user(self.wa_admin).action_purge_permanent()

        self.assertEqual(result.get("res_model"), "flousflow.whatsapp.conversation")
        self.assertFalse(
            self.Conversation.sudo().browse(conversation_id).exists(),
            "conversation must be gone",
        )
        self.assertFalse(
            self.Message.sudo().browse(message_ids).exists(),
            "all messages must be gone",
        )
        self.assertFalse(
            self.env["ir.attachment"].sudo().browse(attachment_id).exists(),
            "the message's own attachment must be gone",
        )
        events = self.AuditEvent.sudo().search(
            [("event_type", "=", "conversation_purged")]
        )
        self.assertEqual(len(events), 1, "exactly one audit event must be written")
        event = events[0]
        self.assertEqual(event.actor_user_id, self.wa_admin)
        self.assertEqual(event.number_id, self.number)
        self.assertFalse(
            event.conversation_id,
            "audit conversation link is set-null after the purge, by design",
        )
        metadata = event.metadata_json or {}
        self.assertEqual(metadata.get("message_count"), 3)
        self.assertEqual(metadata.get("conversation_name"), conversation_ref)
        self.assertEqual(metadata.get("customer_phone"), conversation_phone)
        self.assertIn("3", event.reason)

    def test_supervisor_and_agent_cannot_purge(self):
        conversation, messages, _partner = self._conversation_with_messages(2)
        for user in (self.supervisor, self.agent):
            with self.assertRaises(AccessError):
                conversation.with_user(user).action_purge_permanent()
            with self.assertRaises(AccessError):
                conversation.with_user(user).action_open_purge_wizard()
        self.assertTrue(conversation.sudo().exists())
        self.assertEqual(
            self.Message.sudo().search_count(
                [("conversation_id", "=", conversation.id)]
            ),
            2,
        )
        self.assertFalse(
            self.AuditEvent.sudo().search(
                [("event_type", "=", "conversation_purged")]
            )
        )

    def test_plain_message_unlink_still_denied_for_admin(self):
        _conversation, messages, _partner = self._conversation_with_messages(1)
        with self.assertRaises(AccessError):
            messages.with_user(self.wa_admin).unlink()
        self.assertTrue(messages.sudo().exists())

    @mute_logger("odoo.sql_db")
    def test_plain_conversation_unlink_with_messages_still_blocked(self):
        conversation, _messages, _partner = self._conversation_with_messages(1)
        with self.assertRaises(IntegrityError), self.env.cr.savepoint():
            conversation.with_user(self.wa_admin).unlink()
        self.assertTrue(conversation.sudo().exists())

    def test_purge_leaves_partner_number_team_and_other_conversation(self):
        conversation, _messages, partner = self._conversation_with_messages(2)
        other, other_messages, _p2 = self._conversation_with_messages(
            2, with_partner=False
        )
        conversation.with_user(self.wa_admin).action_purge_permanent()
        self.assertTrue(partner.sudo().exists(), "partner must survive")
        self.assertTrue(self.number.sudo().exists(), "number must survive")
        self.assertTrue(self.team.sudo().exists(), "team must survive")
        self.assertTrue(other.sudo().exists(), "other conversation must survive")
        self.assertEqual(
            self.Message.sudo().search_count(
                [("conversation_id", "=", other.id)]
            ),
            len(other_messages),
        )

    def test_wizard_requires_explicit_confirmation(self):
        conversation, _messages, _partner = self._conversation_with_messages(1)
        Wizard = self.env["flousflow.whatsapp.purge.wizard"].with_user(self.wa_admin)
        wizard = Wizard.create(
            {"conversation_ids": [Command.set([conversation.id])]}
        )
        self.assertIn(conversation.name, wizard.summary)
        self.assertIn("1 message(s)", wizard.summary)
        with self.assertRaises(ValidationError):
            wizard.action_confirm_purge()
        self.assertTrue(conversation.sudo().exists())
        wizard.confirm = True
        wizard.action_confirm_purge()
        self.assertFalse(conversation.sudo().exists())

    def test_wizard_summary_count_on_virtual_record(self):
        # Regression: in the web dialog the summary compute first runs
        # on a virtual (onchange) record whose related conversations
        # carry NewId pseudo-ids; the count must still be exact.
        conversation, _messages, _partner = self._conversation_with_messages(3)
        Wizard = self.env["flousflow.whatsapp.purge.wizard"].with_user(self.wa_admin)
        virtual = Wizard.new(
            {"conversation_ids": [Command.set([conversation.id])]}
        )
        self.assertIn("3 message(s)", virtual.summary)

    def test_zero_message_conversation_plain_unlink_still_works(self):
        conversation = self._new_conversation()
        conversation.with_user(self.wa_admin).unlink()
        self.assertFalse(conversation.sudo().exists())

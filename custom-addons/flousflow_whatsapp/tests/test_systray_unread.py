from odoo import Command

from .common import WhatsAppCommon


class TestSystrayUnread(WhatsAppCommon):
    """Systray unread badge + panel (19.0.1.9.0).

    The counter is the shared team's read state: it rises on inbound
    customer messages only, clears when an authorized user opens the
    conversation through the inbox's message loader, and the systray
    summary must expose exactly the conversations the caller could
    open in the inbox — never more.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Message = cls.env["flousflow.whatsapp.message"]
        agent_group = cls.env.ref("flousflow_whatsapp.group_whatsapp_agent")
        # A second agent scoped to a SECOND number via its own team:
        # the two agents' systray views must stay disjoint.
        cls.agent_c = cls.env["res.users"].create(
            {
                "name": "WhatsApp Agent C",
                "login": "whatsapp-agent-c-systray-test",
                "company_id": cls.company.id,
                "company_ids": [Command.set([cls.company.id])],
                "group_ids": [Command.set([agent_group.id])],
            }
        )
        cls.team_b = cls.Team.create(
            {
                "name": "Support",
                "company_id": cls.company.id,
                "member_ids": [Command.set([cls.agent_c.id])],
            }
        )
        cls.number_b = cls.Number.create(
            {
                "name": "Support Main",
                "phone_number": "+201000000003",
                "company_id": cls.company.id,
                "primary_team_id": cls.team_b.id,
            }
        )
        # An internal user with no WhatsApp group at all.
        cls.outsider = cls.env["res.users"].create(
            {
                "name": "No WhatsApp Access",
                "login": "whatsapp-outsider-systray-test",
                "company_id": cls.company.id,
                "company_ids": [Command.set([cls.company.id])],
                "group_ids": [
                    Command.set([cls.env.ref("base.group_user").id])
                ],
            }
        )

    # -- helpers -----------------------------------------------------

    def _conversation_on(self, number, team, phone, state="unassigned"):
        return self.Conversation.create(
            {
                "company_id": self.company.id,
                "number_id": number.id,
                "team_id": team.id,
                "customer_phone_normalized": phone,
                "customer_display_name": "Customer %s" % phone[-4:],
                "state": state,
            }
        )

    def _inbound(self, conversation, body):
        return self.Message.create(
            {
                "conversation_id": conversation.id,
                "direction": "inbound",
                "source": "customer",
                "message_type": "text",
                "body": body,
                "state": "received",
            }
        )

    def _outbound(self, conversation, body):
        return self.Message.create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "text",
                "body": body,
                "state": "sent",
            }
        )

    def _unread(self, conversation):
        # The counter is maintained by SQL updates; drop the cached
        # ORM value before asserting on it.
        conversation.invalidate_recordset(["unread_count"])
        return conversation.unread_count

    def _systray(self, user, **kwargs):
        return (
            self.Conversation.with_user(user)
            .with_context(lang="en_US")
            .inbox_systray_unread(**kwargs)
        )

    # -- counter mechanics -------------------------------------------

    def test_counter_rises_on_inbound_only(self):
        conversation = self._new_conversation()
        self.assertEqual(self._unread(conversation), 0)
        self._inbound(conversation, "Hello")
        self._inbound(conversation, "Are you there?")
        self.assertEqual(self._unread(conversation), 2)
        self._outbound(conversation, "Yes, how can I help?")
        self.assertEqual(self._unread(conversation), 2)

    def test_opening_in_inbox_clears_counter(self):
        conversation = self._new_conversation(assigned_user=self.agent)
        self._inbound(conversation, "Please help")
        self._inbound(conversation, "It is urgent")
        self.assertEqual(self._unread(conversation), 2)
        self.Message.with_user(self.agent).inbox_load_messages(conversation.id)
        self.assertEqual(self._unread(conversation), 0)
        summary = self._systray(self.agent)
        self.assertEqual(summary["total_unread"], 0)
        self.assertEqual(summary["conversations"], [])

    def test_opening_requires_view_access(self):
        # agent_c is scoped to number_b: opening a conversation of
        # the main number must fail AND leave its counter untouched.
        conversation = self._new_conversation()
        self._inbound(conversation, "For the sales team only")
        with self.assertRaises(Exception):
            self.Message.with_user(self.agent_c).inbox_load_messages(
                conversation.id
            )
        self.assertEqual(self._unread(conversation), 1)

    # -- systray summary ----------------------------------------------

    def test_systray_scopes_per_number_team(self):
        sales_conversation = self._new_conversation()
        self._inbound(sales_conversation, "Sales question")
        self._inbound(sales_conversation, "Second sales question")
        support_conversation = self._conversation_on(
            self.number_b, self.team_b, "+2011775550001"
        )
        self._inbound(support_conversation, "Support question")
        self._inbound(support_conversation, "More support")
        self._inbound(support_conversation, "Even more support")

        sales_summary = self._systray(self.agent)
        self.assertTrue(sales_summary["has_access"])
        self.assertEqual(sales_summary["total_unread"], 2)
        self.assertEqual(
            [row["id"] for row in sales_summary["conversations"]],
            [sales_conversation.id],
        )
        self.assertEqual(
            sales_summary["conversations"][0]["snippet"],
            "Second sales question",
        )
        self.assertEqual(sales_summary["conversations"][0]["unread_count"], 2)

        support_summary = self._systray(self.agent_c)
        self.assertTrue(support_summary["has_access"])
        self.assertEqual(support_summary["total_unread"], 3)
        self.assertEqual(
            [row["id"] for row in support_summary["conversations"]],
            [support_conversation.id],
        )

        # The read state is the TEAM's: the other sales agent sees the
        # same unread conversation as the first one.
        teammate_summary = self._systray(self.agent_b)
        self.assertEqual(teammate_summary["total_unread"], 2)

    def test_systray_outsider_gets_nothing(self):
        conversation = self._new_conversation()
        self._inbound(conversation, "Hello?")
        summary = self._systray(self.outsider)
        self.assertFalse(summary["has_access"])
        self.assertEqual(summary["total_unread"], 0)
        self.assertEqual(summary["conversations"], [])

    def test_systray_order_snippet_and_total_vs_limit(self):
        older = self._new_conversation()
        self._inbound(older, "Older first")
        self._inbound(older, "Older latest")
        newer = self._new_conversation()
        for index in range(4):
            self._inbound(newer, "Newer %d" % index)
        older.write({"last_message_at": "2026-11-29 10:00:00"})
        newer.write({"last_message_at": "2026-11-29 11:00:00"})

        summary = self._systray(self.agent)
        self.assertEqual(summary["total_unread"], 6)
        self.assertEqual(
            [row["id"] for row in summary["conversations"]],
            [newer.id, older.id],
        )
        self.assertEqual(summary["conversations"][0]["snippet"], "Newer 3")
        self.assertEqual(summary["conversations"][1]["snippet"], "Older latest")
        # The badge total is NOT capped by the panel page size.
        limited = self._systray(self.agent, limit=1)
        self.assertEqual(limited["total_unread"], 6)
        self.assertEqual(len(limited["conversations"]), 1)

    def test_systray_excludes_terminal_conversations(self):
        closed = self._conversation_on(
            self.number, self.team, "+2011775550002", state="closed"
        )
        self._inbound(closed, "Too late")
        summary = self._systray(self.agent)
        self.assertEqual(summary["total_unread"], 0)
        self.assertEqual(summary["conversations"], [])

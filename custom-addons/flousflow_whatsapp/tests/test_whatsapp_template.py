from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestWhatsappTemplate(WhatsAppCommon):
    def _template(self, **values):
        defaults = {
            "name": "order_update",
            "language": "en_US",
            "category": "UTILITY",
            "status": "APPROVED",
            "body_text": "Hello {{1}}, your order {{2}} is ready.",
        }
        defaults.update(values)
        return self.env["flousflow.whatsapp.template"].create(defaults)

    def _old_inbound_conversation(self):
        conversation = self._new_conversation(self.agent, state="open")
        conversation.last_inbound_at = fields.Datetime.now() - timedelta(hours=25)
        return conversation

    def test_template_sends_outside_24h_window(self):
        conversation = self._old_inbound_conversation()
        self.assertFalse(conversation.is_within_service_window())
        template = self._template()
        message = template.send_to_conversation(conversation, ["Ahmed", "SO001"])
        self.assertEqual(message.state, "queued")
        self.assertEqual(message.message_type, "template")
        self.assertEqual(message.template_id, template)
        self.assertEqual(message.body, "Hello Ahmed, your order SO001 is ready.")

    def test_freeform_blocked_outside_24h_window(self):
        conversation = self._old_inbound_conversation()
        conversation.with_user(self.agent).acquire_write_lock()
        with self.assertRaises(ValidationError):
            self.env["flousflow.whatsapp.message"].with_user(self.agent).queue_outbound({
                "conversation_id": conversation.id,
                "client_idempotency_key": "template-window-freeform",
                "body": "Free-form after the window closed",
            })

    def test_draft_template_cannot_send(self):
        conversation = self._old_inbound_conversation()
        template = self._template(status="DRAFT")
        with self.assertRaises(UserError):
            template.send_to_conversation(conversation, ["Ahmed", "SO001"])

    def test_template_send_rejects_closed_conversation(self):
        conversation = self._new_conversation(self.agent, state="closed")
        with self.assertRaises(ValidationError):
            self._template().send_to_conversation(conversation, ["Ahmed", "SO001"])

    def test_template_rule_values_come_from_business_record(self):
        # The rule reads the SAME partner record Sales/Accounting use.
        partner = self.env["res.partner"].create({
            "name": "Acme Trading",
            "phone": "+201000000055",
            "company_id": self.company.id,
        })
        template = self._template(body_text="Hello {{1}}, welcome.")
        rule = self.env["flousflow.whatsapp.template.rule"].create({
            "model_id": self.env["ir.model"]._get("res.partner").id,
            "template_id": template.id,
            "mapping_line_ids": [(0, 0, {"variable_number": 1, "field_path": "name"})],
        })
        self.assertEqual(rule.values_for_record(partner), ["Acme Trading"])

    def test_template_rule_sends_for_record(self):
        partner = self.env["res.partner"].create({
            "name": "Acme Trading",
            "phone": "+201000000056",
            "company_id": self.company.id,
        })
        template = self._template(body_text="Hello {{1}}, welcome.")
        rule = self.env["flousflow.whatsapp.template.rule"].create({
            "model_id": self.env["ir.model"]._get("res.partner").id,
            "template_id": template.id,
            "mapping_line_ids": [(0, 0, {"variable_number": 1, "field_path": "name"})],
        })
        conversation = self._old_inbound_conversation()
        message = rule.send_for_record(partner, conversation)
        self.assertEqual(message.state, "queued")
        self.assertEqual(message.body, "Hello Acme Trading, welcome.")

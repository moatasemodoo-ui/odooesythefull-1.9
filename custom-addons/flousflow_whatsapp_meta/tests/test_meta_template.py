import json
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.flousflow_whatsapp_meta.models import meta_api as meta_api_module
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "flousflow_whatsapp_meta")
class TestMetaTemplateSending(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.team = cls.env["flousflow.whatsapp.team"].create(
            {"name": "Meta Template Team", "company_id": cls.company.id}
        )
        cls.number = cls.env["flousflow.whatsapp.number"].create(
            {
                "name": "Meta Template Number",
                "phone_number": "+201000000010",
                "company_id": cls.company.id,
                "primary_team_id": cls.team.id,
                "meta_phone_number_id": "123456789012345",
                "meta_access_token": "test-token",
                "meta_connection_state": "connected",
            }
        )
        cls.template = cls.env["flousflow.whatsapp.template"].create(
            {
                "name": "order_update",
                "language": "en_US",
                "category": "UTILITY",
                "status": "APPROVED",
                "body_text": "Hello {{1}}, your order {{2}} is ready.",
            }
        )

    def _conversation(self, **values):
        defaults = {
            "company_id": self.company.id,
            "number_id": self.number.id,
            "team_id": self.team.id,
            "customer_phone_normalized": "+201177000001",
            "state": "open",
        }
        defaults.update(values)
        return self.env["flousflow.whatsapp.conversation"].sudo().create(defaults)

    def _api(self):
        return self.env["flousflow.whatsapp.meta.api"]

    def _mock_graph(self, test_case, result=None):
        captured = {}

        def fake_graph(api_self, number, method, path, params=None, payload=None, **kwargs):
            captured["method"] = method
            captured["path"] = path
            captured["payload"] = payload
            return result or {"messages": [{"id": "wamid.test123"}]}

        patcher = patch.object(
            type(self._api()), "_graph_request", autospec=True, side_effect=fake_graph
        )
        test_case.addCleanup(patcher.stop)
        patcher.start()
        return captured

    def test_template_payload_sends_name_language_and_parameters(self):
        conversation = self._conversation()
        message = self._api().queue_template_message(
            conversation, self.template, ["Ahmed", "SO001"]
        )
        captured = self._mock_graph(self)
        external_id = self._api().send_template_message(message)
        self.assertEqual(external_id, "wamid.test123")
        self.assertEqual(captured["method"], "POST")
        self.assertTrue(captured["path"].endswith("/messages"))
        payload = captured["payload"]
        self.assertEqual(payload["type"], "template")
        self.assertEqual(payload["to"], "201177000001")
        self.assertEqual(payload["template"]["name"], "order_update")
        self.assertEqual(payload["template"]["language"], {"code": "en_US"})
        body_component = payload["template"]["components"][0]
        self.assertEqual(body_component["type"], "body")
        self.assertEqual(
            body_component["parameters"],
            [{"type": "text", "text": "Ahmed"}, {"type": "text", "text": "SO001"}],
        )

    def test_template_send_does_not_require_service_window(self):
        conversation = self._conversation(
            last_inbound_at=fields.Datetime.now() - timedelta(hours=25)
        )
        self.assertFalse(conversation.is_within_service_window())
        message = self._api().queue_template_message(
            conversation, self.template, ["Ahmed", "SO001"]
        )
        captured = self._mock_graph(self)
        self._api().send_template_message(message)
        self.assertEqual(captured["payload"]["type"], "template")

    def test_template_values_reconstructed_from_rendered_body(self):
        # Messages queued by the internal template engine carry only
        # the rendered body; Meta still gets the right {{n}} values.
        conversation = self._conversation()
        message = self.template.send_to_conversation(conversation, ["Ahmed", "SO001"])
        self.assertFalse(message.meta_template_values)
        captured = self._mock_graph(self)
        self._api().send_template_message(message)
        parameters = captured["payload"]["template"]["components"][0]["parameters"]
        self.assertEqual(
            parameters,
            [{"type": "text", "text": "Ahmed"}, {"type": "text", "text": "SO001"}],
        )

    def test_extra_components_are_passed_through(self):
        conversation = self._conversation()
        message = self._api().queue_template_message(
            conversation, self.template, ["Ahmed", "SO001"]
        )
        button = {
            "type": "button",
            "sub_type": "url",
            "index": "0",
            "parameters": [{"type": "text", "text": "SO001"}],
        }
        captured = self._mock_graph(self)
        self._api().send_template_message(message, components=[button])
        self.assertIn(button, captured["payload"]["template"]["components"])

    def test_draft_template_is_rejected(self):
        conversation = self._conversation()
        draft = self.env["flousflow.whatsapp.template"].create(
            {
                "name": "order_update_draft",
                "language": "en_US",
                "category": "UTILITY",
                "status": "DRAFT",
                "body_text": "Hello {{1}}.",
            }
        )
        message = self.env["flousflow.whatsapp.message"].sudo().create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "template",
                "body": "Hello Ahmed.",
                "template_id": draft.id,
                "client_idempotency_key": "meta-template-draft",
                "state": "queued",
            }
        )
        with self.assertRaises(meta_api_module.MetaAPIError) as caught:
            self._api().send_template_message(message)
        self.assertEqual(caught.exception.code, "template_not_approved")

    def test_unrecoverable_values_raise_clear_error(self):
        conversation = self._conversation()
        message = self.env["flousflow.whatsapp.message"].sudo().create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "template",
                "body": "Text that does not match the template at all.",
                "template_id": self.template.id,
                "client_idempotency_key": "meta-template-no-values",
                "state": "queued",
            }
        )
        with self.assertRaises(meta_api_module.MetaAPIError) as caught:
            self._api().send_template_message(message)
        self.assertEqual(caught.exception.code, "template_values_missing")

    def test_queue_template_message_stores_values_and_body(self):
        conversation = self._conversation()
        message = self._api().queue_template_message(
            conversation, self.template, ["Ahmed", "SO001"]
        )
        self.assertEqual(message.state, "queued")
        self.assertEqual(message.message_type, "template")
        self.assertEqual(json.loads(message.meta_template_values), ["Ahmed", "SO001"])
        self.assertEqual(message.body, "Hello Ahmed, your order SO001 is ready.")

    def test_send_message_dispatches_template_to_meta(self):
        # The outbox cron calls send_message; a template message must
        # reach the template endpoint, not the free-form branch.
        conversation = self._conversation(
            last_inbound_at=fields.Datetime.now() - timedelta(hours=25)
        )
        message = self._api().queue_template_message(
            conversation, self.template, ["Ahmed", "SO001"]
        )
        captured = self._mock_graph(self)
        external_id = self._api().send_message(message)
        self.assertEqual(external_id, "wamid.test123")
        self.assertEqual(captured["payload"]["type"], "template")

    def test_freeform_still_blocked_outside_window(self):
        old = fields.Datetime.now() - timedelta(hours=25)
        conversation = self._conversation(last_inbound_at=old, waiting_since=old)
        message = self.env["flousflow.whatsapp.message"].sudo().create(
            {
                "conversation_id": conversation.id,
                "direction": "outbound",
                "source": "odoo",
                "message_type": "text",
                "body": "Free-form after the window closed.",
                "client_idempotency_key": "meta-template-freeform",
                "state": "queued",
            }
        )
        with self.assertRaises(meta_api_module.MetaAPIError) as caught:
            self._api().send_message(message)
        self.assertEqual(caught.exception.code, "outside_customer_service_window")

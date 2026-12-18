# -*- coding: utf-8 -*-
"""Phase 3B: WhatsApp campaigns — opt-in guardrails, rate-controlled
batch queueing through the existing template send path (mocked: the
fake creates the outbox message record exactly like
``send_to_conversation`` does, so no external call ever happens),
and delivery statistics."""
import uuid
from unittest import mock

from odoo import fields
from odoo.tests.common import tagged

from .common import WhatsAppCommon
from ..models.whatsapp_template import FlousflowWhatsappTemplate


def _fake_send_to_conversation(template, conversation, values=None, attachment=False):
    """Stand-in for the template engine's send: creates the queued
    outbox message (the connector would claim it later) without any
    external call."""
    return template.env["flousflow.whatsapp.message"].sudo().create(
        {
            "conversation_id": conversation.id,
            "direction": "outbound",
            "source": "odoo",
            "message_type": "template",
            "body": template.render_body(values),
            "template_id": template.id,
            "client_idempotency_key": "campaign-test-%s" % uuid.uuid4().hex,
            "state": "queued",
            "next_attempt_at": fields.Datetime.now(),
        }
    )


@tagged("post_install", "-at_install")
class TestWhatsappCampaign(WhatsAppCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Campaign = cls.env["flousflow.whatsapp.campaign"]
        cls.template = cls.env["flousflow.whatsapp.template"].create(
            {
                "name": "campaign_promo",
                "language": "en_US",
                "category": "MARKETING",
                "status": "APPROVED",
                "body_text": "Hello {{1}}, we have an offer for you!",
                "body_examples": "Customer",
            }
        )
        cls.tag = cls.env["res.partner.category"].create(
            {"name": "Campaign Audience (test)"}
        )

        def make_partner(name, phone, opt_in):
            return cls.env["res.partner"].create(
                {
                    "name": name,
                    "phone": phone,
                    "whatsapp_opt_in": opt_in,
                    "category_id": [(6, 0, [cls.tag.id])],
                    "company_id": cls.company.id,
                }
            )

        cls.eligible = [
            make_partner("Eligible One", "+201111111101", True),
            make_partner("Eligible Two", "+201111111102", True),
            make_partner("Eligible Three", "+201111111103", True),
        ]
        cls.no_opt_in = make_partner("No Opt In", "+201111111104", False)
        cls.no_phone = make_partner("No Phone", False, True)

    def _campaign(self, rate=20):
        return self.Campaign.create(
            {
                "name": "Test Campaign",
                "number_id": self.number.id,
                "template_id": self.template.id,
                "tag_ids": [(6, 0, [self.tag.id])],
                "rate_per_minute": rate,
            }
        )

    def test_opt_in_filtering(self):
        campaign = self._campaign()
        campaign.action_build_audience()
        self.assertEqual(campaign.recipient_total, 5)
        self.assertEqual(campaign.count_excluded, 2)
        self.assertEqual(campaign.count_pending, 3)
        excluded = campaign.recipient_ids.filtered("excluded")
        reasons = {r.partner_id: r.exclusion_reason for r in excluded}
        self.assertIn("opt-in", reasons[self.no_opt_in])
        self.assertIn("phone", reasons[self.no_phone])
        eligible = campaign.recipient_ids.filtered(
            lambda r: r.state == "pending"
        ).mapped("partner_id")
        self.assertEqual(set(eligible.ids), {p.id for p in self.eligible})

    def test_batch_queueing_respects_rate_and_finishes(self):
        campaign = self._campaign(rate=2)
        campaign.action_build_audience()
        campaign.action_schedule()
        with mock.patch.object(
            FlousflowWhatsappTemplate,
            "send_to_conversation",
            _fake_send_to_conversation,
        ):
            self.env["flousflow.whatsapp.campaign"].cron_process_campaigns()
            campaign.invalidate_recordset()
            self.assertEqual(campaign.state, "sending")
            self.assertEqual(campaign.count_queued, 2)
            self.assertEqual(campaign.count_pending, 1)
            # Conversations were opened in the shared inbox.
            self.assertTrue(
                all(
                    r.conversation_id
                    for r in campaign.recipient_ids.filtered(
                        lambda r: r.state == "queued"
                    )
                )
            )
            self.env["flousflow.whatsapp.campaign"].cron_process_campaigns()
            campaign.invalidate_recordset()
            self.assertEqual(campaign.state, "done")
            self.assertEqual(campaign.count_queued, 3)
            self.assertEqual(campaign.count_pending, 0)

    def test_stats_math_from_message_states(self):
        campaign = self._campaign()
        campaign.action_build_audience()
        campaign.action_schedule()
        with mock.patch.object(
            FlousflowWhatsappTemplate,
            "send_to_conversation",
            _fake_send_to_conversation,
        ):
            self.env["flousflow.whatsapp.campaign"].cron_process_campaigns()
        recipients = campaign.recipient_ids.filtered(
            lambda r: r.state == "queued"
        )
        self.assertEqual(len(recipients), 3)
        recipients[0].message_id.mark_sent()
        recipients[1].message_id.mark_delivered()
        recipients[2].message_id.mark_read()
        campaign.invalidate_recordset()
        self.assertEqual(campaign.count_sent, 1)
        self.assertEqual(campaign.count_delivered, 1)
        self.assertEqual(campaign.count_read, 1)
        # delivered+read over (sent+delivered+read+failed) = 2/3
        self.assertAlmostEqual(campaign.delivery_rate, 200.0 / 3.0, places=1)
        self.assertAlmostEqual(campaign.read_rate, 100.0 / 3.0, places=1)

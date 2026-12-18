# -*- coding: utf-8 -*-
"""Daily WhatsApp summary (19.0.2.0.0): composition truth + safety.

Seeded figures (main company, fresh gate DB):
* partner A invoice yesterday 1,000.00 unpaid; partner B invoice
  yesterday 250.00 unpaid  -> invoices_summary('yesterday') =
  2 invoices / 1,250.00 total / 1,250.00 unpaid; top debts A 1,000,
  B 250, total 1,250.
* one sale order confirmed today (500.00 line + the chart's default
  sales tax) -> sales_summary('today') = 1 order / order.amount_total.
* a dedicated bank journal whose liquidity account receives a posted
  700.00 debit -> journal_balances reports 700.00 for it.
* a storable product with no stock -> low_stock lists it; a product
  stocked at 10 -> it does not.
"""
from datetime import timedelta

from odoo import fields
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase

from ..services.ai_tools import EsyAiTools

MANAGER_RAW = "+967 700 123 456"
MANAGER_NORMALIZED = "+967700123456"
MANAGER_MASKED = "+967*****3456"


class TestDailySummary(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.Log = cls.env["esy.ai.summary.log"]
        cls.Params = cls.env["ir.config_parameter"].sudo()
        today = fields.Date.today()
        yesterday = today - timedelta(days=1)
        cls.today = today

        Partner = cls.env["res.partner"]
        cls.partner_a = Partner.create({"name": "Customer Debtor A"})
        cls.partner_b = Partner.create({"name": "Customer Debtor B"})

        Move = cls.env["account.move"]
        for partner, amount in ((cls.partner_a, 1000.0), (cls.partner_b, 250.0)):
            invoice = Move.create(
                {
                    "move_type": "out_invoice",
                    "partner_id": partner.id,
                    "invoice_date": yesterday,
                    "invoice_line_ids": [
                        (
                            0,
                            0,
                            {
                                "name": "Seeded sale",
                                "quantity": 1.0,
                                "price_unit": amount,
                            },
                        )
                    ],
                }
            )
            invoice.action_post()

        Product = cls.env["product.product"]
        cls.product = Product.create(
            {"name": "Summary Widget", "type": "consu", "list_price": 500.0}
        )
        order = cls.env["sale.order"].create(
            {
                "partner_id": cls.partner_a.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": cls.product.id,
                            "product_uom_qty": 1.0,
                            "price_unit": 500.0,
                        },
                    )
                ],
            }
        )
        order.action_confirm()
        # The chart's default sales tax applies on top of the 500.00
        # line; ground truth for the assertions is the order itself.
        cls.order = order
        cls.order_total_fmt = "{:,.2f}".format(order.amount_total)

        # A bank journal with a posted 700.00 balance on its liquidity
        # account (balanced by a credit on any other company account).
        cls.bank_journal = cls.env["account.journal"].create(
            {"name": "Summary Bank", "type": "bank", "code": "SUMB"}
        )
        if not cls.bank_journal.default_account_id:
            cls.bank_journal.default_account_id = cls.env["account.account"].create(
                {
                    "name": "Summary Bank Liquidity",
                    "code": "SUMB001",
                    "account_type": "asset_cash",
                }
            )
        liquidity = cls.bank_journal.default_account_id
        other_account = cls.env["account.account"].search(
            [
                ("company_ids", "in", [cls.company.id]),
                ("id", "!=", liquidity.id),
                ("account_type", "not in", ("asset_receivable", "liability_payable")),
            ],
            limit=1,
        )
        bank_move = Move.create(
            {
                "journal_id": cls.bank_journal.id,
                "date": today,
                "line_ids": [
                    (0, 0, {"account_id": liquidity.id, "debit": 700.0, "credit": 0.0}),
                    (
                        0,
                        0,
                        {"account_id": other_account.id, "debit": 0.0, "credit": 700.0},
                    ),
                ],
            }
        )
        bank_move.action_post()

        cls.low_product = Product.create(
            {"name": "Low Summary Product", "type": "consu", "is_storable": True}
        )
        cls.full_product = Product.create(
            {"name": "Stocked Summary Product", "type": "consu", "is_storable": True}
        )
        warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        cls.env["stock.quant"].create(
            {
                "product_id": cls.full_product.id,
                "location_id": warehouse.lot_stock_id.id,
                "quantity": 10.0,
            }
        )

        # WhatsApp: one team + one CONNECTED number on the company.
        cls.team = cls.env["flousflow.whatsapp.team"].create(
            {"name": "Summary Team", "company_id": cls.company.id}
        )
        cls.number = cls.env["flousflow.whatsapp.number"].create(
            {
                "name": "Summary Main",
                "phone_number": "+967111111111",
                "company_id": cls.company.id,
                "primary_team_id": cls.team.id,
                "state": "connected",
            }
        )

    # -- helpers ------------------------------------------------------
    def _set_params(self, enabled="True", number=MANAGER_RAW):
        self.Params.set_param("esy_ai_assistant.daily_summary_enabled", enabled)
        self.Params.set_param("esy_ai_assistant.daily_summary_number", number)

    def _today_logs(self, state=None):
        domain = [("run_date", "=", self.today)]
        if state:
            domain.append(("state", "=", state))
        return self.Log.search(domain)

    def _queued_summary_messages(self):
        return self.env["flousflow.whatsapp.message"].search(
            [
                (
                    "client_idempotency_key",
                    "=",
                    "esy-ai-daily-summary-%s-%s" % (self.company.id, self.today),
                )
            ]
        )

    # -- tool truth ---------------------------------------------------
    def test_tools_match_ground_truth(self):
        tools = EsyAiTools(self.env)
        invoices = tools.invoices_summary("yesterday")
        self.assertEqual(invoices["invoices"], 2)
        self.assertEqual(invoices["total"], 1250.0)
        self.assertEqual(invoices["unpaid"], 1250.0)
        orders = tools.sales_summary("today")
        self.assertEqual(orders["orders"], 1)
        self.assertEqual(orders["total"], round(self.order.amount_total, 2))
        balances = {j["name"]: j["balance"] for j in tools.journal_balances()["journals"]}
        self.assertEqual(balances.get("Summary Bank"), 700.0)
        debts = tools.top_debts(5)
        self.assertEqual(debts["total"], 1250.0)
        self.assertEqual(debts["debts"][0], {"name": "Customer Debtor A", "amount": 1000.0})
        self.assertEqual(debts["debts"][1], {"name": "Customer Debtor B", "amount": 250.0})
        low_names = [p["name"] for p in tools.low_stock(10)["products"]]
        self.assertTrue(any("Low Summary Product" in name for name in low_names))
        self.assertFalse(any("Stocked Summary Product" in name for name in low_names))

    # -- the send path --------------------------------------------------
    def test_send_composes_truth_and_queues_once(self):
        self._set_params()
        self.assertTrue(self.Log.run_scheduled_summary())
        sent = self._today_logs("sent")
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent.recipient_masked, MANAGER_MASKED)
        body = sent.body
        self.assertIn("فواتير أمس: 2 فاتورة بإجمالي 1,250.00", body)
        self.assertIn("غير المسدد منها: 1,250.00", body)
        self.assertIn(
            "طلبات اليوم المؤكدة: 1 طلب بإجمالي %s" % self.order_total_fmt, body
        )
        self.assertIn("- Summary Bank: 700.00", body)
        self.assertIn("- Customer Debtor A: 1,000.00", body)
        self.assertIn("- Customer Debtor B: 250.00", body)
        self.assertIn("إجمالي الأرصدة المستحقة: 1,250.00", body)
        self.assertIn("Low Summary Product", body)
        messages = self._queued_summary_messages()
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages.state, "queued")
        self.assertEqual(messages.body, body)
        self.assertEqual(
            messages.conversation_id.customer_phone_normalized, MANAGER_NORMALIZED
        )
        self.assertEqual(messages.conversation_id.number_id, self.number)
        self.assertEqual(sent.whatsapp_message_id, messages)

        # Idempotency: a second run the same day queues nothing new.
        self.assertTrue(self.Log.run_scheduled_summary())
        self.assertEqual(len(self._today_logs("sent")), 1)
        self.assertEqual(len(self._queued_summary_messages()), 1)

    # -- the three no-send paths ---------------------------------------
    def test_disabled_sends_nothing(self):
        self._set_params(enabled="False")
        self.assertTrue(self.Log.run_scheduled_summary())
        self.assertEqual(len(self._today_logs("sent")), 0)
        self.assertTrue(self._today_logs("skipped"))
        self.assertEqual(len(self._queued_summary_messages()), 0)

    def test_empty_number_sends_nothing(self):
        self._set_params(enabled="True", number="")
        self.assertTrue(self.Log.run_scheduled_summary())
        self.assertEqual(len(self._today_logs("sent")), 0)
        self.assertTrue(self._today_logs("skipped"))
        self.assertEqual(len(self._queued_summary_messages()), 0)

    def test_no_connected_number_sends_nothing(self):
        self._set_params()
        self.number.write({"state": "draft"})
        self.assertTrue(self.Log.run_scheduled_summary())
        self.assertEqual(len(self._today_logs("sent")), 0)
        self.assertTrue(self._today_logs("skipped"))
        self.assertEqual(len(self._queued_summary_messages()), 0)

    def test_invalid_number_fails_traced(self):
        # No digits at all, and a short local-format number that would
        # reach the WRONG subscriber if queued as-is: both must fail
        # traced, with nothing queued.
        for bad in ("not-a-phone", "12345", "700123456"):
            self._set_params(enabled="True", number=bad)
            self.assertTrue(self.Log.run_scheduled_summary())
            self.assertEqual(len(self._today_logs("sent")), 0)
            self.assertTrue(self._today_logs("failed"))
            self.assertEqual(len(self._queued_summary_messages()), 0)

    # -- access control --------------------------------------------------
    def test_plain_user_cannot_touch_summary(self):
        plain = self.env["res.users"].create(
            {
                "name": "Plain Summary User",
                "login": "plain-summary-user",
                "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            }
        )
        with self.assertRaises(AccessError):
            self.Log.with_user(plain).search([])
        with self.assertRaises(AccessError):
            self.env["res.config.settings"].with_user(plain).create(
                {"esy_ai_assistant_daily_summary_number": "+967700000000"}
            )

# -*- coding: utf-8 -*-
from odoo import Command
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase

from odoo.addons.account.tests.common import AccountTestInvoicingCommon


def _make_user(env, name, login):
    return env["res.users"].create(
        {
            "name": name,
            "login": login,
            "group_ids": [Command.set([env.ref("base.group_user").id])],
        }
    )


class TestApprovalChain(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.approver1 = _make_user(cls.env, "Approver One", "esy-approver-1")
        cls.approver2 = _make_user(cls.env, "Approver Two", "esy-approver-2")
        cls.partner = cls.env["res.partner"].create({"name": "Payee Partner"})

    def _category(self, steps):
        return self.env["esy.approval.category"].create(
            {
                "name": "Payment Requests (test)",
                "scope": "payment_request",
                "step_ids": [
                    Command.create(
                        {
                            "name": label,
                            "sequence": seq,
                            "approver_type": "user",
                            "user_id": user.id,
                            "min_amount": minimum,
                        }
                    )
                    for label, seq, user, minimum in steps
                ],
            }
        )

    def _payment_request(self, amount):
        return self.env["esy.payment.request"].create(
            {"partner_id": self.partner.id, "amount": amount, "memo": "test"}
        )

    def test_chain_routing_by_amount_and_approve_unblocks(self):
        self._category(
            [
                ("Manager", 10, self.approver1, 0.0),
                ("Director", 20, self.approver2, 1000.0),
            ]
        )
        # 500 reaches only the first tier.
        small = self._payment_request(500.0)
        small.action_submit()
        self.assertEqual(small.state, "submitted")
        request = small.approval_request_id
        self.assertEqual(len(request.line_ids), 1)
        self.assertEqual(request.current_line_id.user_id, self.approver1)
        # The second approver cannot decide the first step.
        with self.assertRaises(AccessError):
            request.with_user(self.approver2).action_approve()
        # Payment is blocked while pending.
        with self.assertRaises(UserError):
            small.action_mark_paid()
        request.with_user(self.approver1).action_approve()
        self.assertEqual(request.state, "approved")
        self.assertEqual(small.state, "approved")
        small.action_mark_paid()
        self.assertEqual(small.state, "paid")

        # 5000 climbs both tiers.
        big = self._payment_request(5000.0)
        big.action_submit()
        request = big.approval_request_id
        self.assertEqual(len(request.line_ids), 2)
        request.with_user(self.approver1).action_approve()
        self.assertEqual(request.state, "pending")
        self.assertEqual(request.current_line_id.user_id, self.approver2)
        request.with_user(self.approver2).action_approve()
        self.assertEqual(request.state, "approved")
        self.assertEqual(big.state, "approved")

    def test_reject_blocks_payment(self):
        self._category([("Manager", 10, self.approver1, 0.0)])
        doc = self._payment_request(250.0)
        doc.action_submit()
        request = doc.approval_request_id
        wizard = (
            self.env["esy.approval.reject.wizard"]
            .with_user(self.approver1)
            .create(
                {"request_id": request.id, "reason": "Missing invoice copy"}
            )
        )
        wizard.action_reject()
        self.assertEqual(request.state, "rejected")
        self.assertEqual(request.rejection_reason, "Missing invoice copy")
        self.assertEqual(doc.state, "rejected")
        with self.assertRaises(UserError):
            doc.action_mark_paid()

    def test_below_lowest_tier_auto_approves(self):
        self._category([("Director", 10, self.approver2, 10000.0)])
        doc = self._payment_request(50.0)
        doc.action_submit()
        self.assertEqual(doc.approval_request_id.state, "approved")
        self.assertEqual(doc.state, "approved")
        doc.action_mark_paid()
        self.assertEqual(doc.state, "paid")


class TestAccountPaymentGate(AccountTestInvoicingCommon):
    def test_payment_posting_is_gated(self):
        approver = self.env.user
        self.env["esy.approval.category"].create(
            {
                "name": "Payments (test)",
                "scope": "account_payment",
                "step_ids": [
                    Command.create(
                        {
                            "name": "Finance",
                            "sequence": 10,
                            "approver_type": "user",
                            "user_id": approver.id,
                            "min_amount": 0.0,
                        }
                    )
                ],
            }
        )
        partner = self.env["res.partner"].create({"name": "Supplier"})
        payment = self.env["account.payment"].create(
            {
                "payment_type": "outbound",
                "partner_type": "supplier",
                "partner_id": partner.id,
                "amount": 120.0,
                "journal_id": self.company_data["default_journal_bank"].id,
            }
        )
        with self.assertRaises(UserError):
            payment.action_post()
        payment.action_request_approval()
        self.assertEqual(payment.approval_state, "pending")
        with self.assertRaises(UserError):
            payment.action_post()
        payment.approval_request_id.action_approve()
        self.assertEqual(payment.approval_state, "approved")
        payment.action_post()
        self.assertEqual(payment.move_id.state, "posted")


class TestPurchaseAndSaleGates(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.approver = _make_user(cls.env, "Gate Approver", "esy-gate-approver")
        cls.partner = cls.env["res.partner"].create({"name": "Trading Partner"})
        cls.product = cls.env["product.product"].create(
            {"name": "Gate Service", "type": "service", "list_price": 100.0}
        )

    def _category(self, scope, **extra):
        vals = {
            "name": "%s (test)" % scope,
            "scope": scope,
            "step_ids": [
                Command.create(
                    {
                        "name": "Approver",
                        "sequence": 10,
                        "approver_type": "user",
                        "user_id": self.approver.id,
                        "min_amount": 0.0,
                    }
                )
            ],
        }
        vals.update(extra)
        return self.env["esy.approval.category"].create(vals)

    def test_purchase_confirm_is_gated(self):
        self._category("purchase_order")
        order = self.env["purchase.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "name": "Gate Service",
                            "product_qty": 1.0,
                            "price_unit": 100.0,
                            "date_planned": "2026-01-05 00:00:00",
                        }
                    )
                ],
            }
        )
        with self.assertRaises(UserError):
            order.button_confirm()
        order.action_request_approval()
        order.approval_request_id.with_user(self.approver).action_approve()
        order.button_confirm()
        self.assertEqual(order.state, "purchase")

    def test_sale_discount_is_gated_by_threshold(self):
        self._category("sale_discount", max_discount_percent=10.0)
        order = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "name": "Gate Service",
                            "product_uom_qty": 1.0,
                            "price_unit": 100.0,
                            "discount": 25.0,
                        }
                    )
                ],
            }
        )
        with self.assertRaises(UserError):
            order.action_confirm()
        order.action_request_approval()
        order.approval_request_id.with_user(self.approver).action_approve()
        order.action_confirm()
        self.assertEqual(order.state, "sale")

        # A discount under the threshold confirms with no approval.
        small = self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    Command.create(
                        {
                            "product_id": self.product.id,
                            "name": "Gate Service",
                            "product_uom_qty": 1.0,
                            "price_unit": 100.0,
                            "discount": 5.0,
                        }
                    )
                ],
            }
        )
        small.action_confirm()
        self.assertEqual(small.state, "sale")

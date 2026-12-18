# -*- coding: utf-8 -*-
import base64

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase

# 1x1 transparent PNG, enough to stand in for a drawn signature image.
PNG_1X1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
    'Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=')


class TestEsySignature(TransactionCase):
    def setUp(self):
        super().setUp()
        self.partner = self.env['res.partner'].create({
            'name': 'Signing Customer', 'customer_rank': 1,
        })
        self.product = self.env['product.product'].create({
            'name': 'Signature Service', 'type': 'service',
            'list_price': 50.0, 'sale_ok': True,
        })
        self.order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_uom_qty': 1.0,
                'price_unit': 50.0,
            })],
        })

    def test_order_confirm_without_signature_rejected(self):
        self.assertEqual(self.order.esy_signature_state, 'unsigned')
        with self.assertRaises(UserError):
            self.order.action_confirm_esy_signature()

    def test_order_sign_defaults_signer_and_date(self):
        self.order.signature = base64.b64encode(PNG_1X1)
        self.order.action_confirm_esy_signature()
        self.assertEqual(self.order.esy_signature_state, 'signed')
        self.assertEqual(self.order.signed_by, 'Signing Customer')
        self.assertTrue(self.order.signed_on)

    def test_order_clear_blocked_after_confirm(self):
        self.order.signature = base64.b64encode(PNG_1X1)
        self.order.action_confirm_esy_signature()
        self.order.action_confirm()
        with self.assertRaises(UserError):
            self.order.action_clear_esy_signature()
        self.assertEqual(self.order.esy_signature_state, 'signed')

    def test_contract_sign_and_clear(self):
        contract = self.env['esy.sale.contract'].create({
            'partner_id': self.partner.id,
            'date_start': '2026-01-01',
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'name': 'Signature Service',
                'product_uom_qty': 1.0,
                'price_unit': 50.0,
            })],
        })
        self.assertEqual(contract.esy_signature_state, 'unsigned')
        with self.assertRaises(UserError):
            contract.action_confirm_esy_signature()
        contract.esy_signature = base64.b64encode(PNG_1X1)
        contract.action_confirm_esy_signature()
        self.assertEqual(contract.esy_signature_state, 'signed')
        self.assertEqual(contract.esy_signed_by, 'Signing Customer')
        contract.action_clear_esy_signature()
        self.assertEqual(contract.esy_signature_state, 'unsigned')

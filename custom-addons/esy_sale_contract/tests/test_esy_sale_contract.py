# -*- coding: utf-8 -*-
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase


class TestEsySaleContract(TransactionCase):
    def setUp(self):
        super().setUp()
        self.partner = self.env['res.partner'].create({'name': 'Contract Customer'})
        self.product = self.env['product.product'].create({
            'name': 'Contract Service', 'type': 'service',
            'list_price': 100.0, 'sale_ok': True,
        })

    def _create_contract(self, **kwargs):
        vals = {
            'partner_id': self.partner.id,
            'date_start': '2026-01-01',
            'date_end': '2026-12-31',
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'name': 'Contract Service',
                'product_uom_qty': 2.0,
                'price_unit': 100.0,
            })],
        }
        vals.update(kwargs)
        return self.env['esy.sale.contract'].create(vals)

    def test_value_is_sum_of_lines(self):
        contract = self._create_contract()
        self.assertEqual(contract.amount_total, 200.0)
        self.assertEqual(contract.state, 'draft')
        self.assertTrue(contract.name.startswith('SC/'))

    def test_end_before_start_rejected(self):
        with self.assertRaises(ValidationError):
            self._create_contract(date_start='2026-12-31', date_end='2026-01-01')

    def test_activate_requires_lines(self):
        contract = self._create_contract(line_ids=[])
        with self.assertRaises(UserError):
            contract.action_activate()

    def test_activate_and_create_quotation(self):
        contract = self._create_contract()
        contract.action_activate()
        self.assertEqual(contract.state, 'active')
        action = contract.action_create_quotation()
        order = self.env['sale.order'].browse(action['res_id'])
        self.assertEqual(order.contract_id, contract)
        self.assertEqual(order.partner_id, self.partner)
        self.assertEqual(len(order.order_line), 1)
        self.assertEqual(order.amount_total, 200.0)
        self.assertEqual(contract.order_count, 1)

    def test_cron_marks_expired(self):
        contract = self._create_contract(
            date_start='2020-01-01', date_end='2020-06-01')
        contract.action_activate()
        self.env['esy.sale.contract']._cron_mark_expired()
        self.assertEqual(contract.state, 'expired')

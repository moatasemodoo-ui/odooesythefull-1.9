from psycopg2 import IntegrityError

from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger


class TestCarrierWallet(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Wallet = cls.env['travel.carrier.wallet']
        cls.Line = cls.env['travel.carrier.wallet.line']
        cls.Booking = cls.env['travel.booking']
        cls.company = cls.env.company
        cls.transport_type = cls.env.ref(
            'travel_tourism.travel_service_transport')
        cls.hotel_type = cls.env.ref('travel_tourism.travel_service_hotel')
        cls.carrier = cls.env['res.partner'].create({
            'name': 'Test Land Carrier', 'is_company': True,
            'supplier_rank': 1,
        })
        cls.customer = cls.env['res.partner'].create({
            'name': 'Test Customer', 'customer_rank': 1,
        })
        cls.wallet = cls.Wallet.create({
            'carrier_id': cls.carrier.id,
            'company_id': cls.company.id,
            'commission_rate': 10.0,
        })

    # -- helpers ---------------------------------------------------------
    def _topup(self, amount, line_type='topup'):
        wizard = self.env['travel.carrier.wallet.topup'].create({
            'wallet_id': self.wallet.id, 'amount': amount,
            'line_type': line_type,
        })
        wizard.action_apply()
        self.wallet.invalidate_recordset()
        return wizard

    def _booking(self, lines, carrier=None, service_type=None):
        booking = self.Booking.create({
            'partner_id': self.customer.id,
            'service_type_id': (service_type or self.transport_type).id,
            'carrier_id': carrier.id if carrier else False,
            'departure_date': '2027-01-15',
        })
        for service_type, price in lines:
            self.env['travel.booking.line'].create({
                'booking_id': booking.id,
                'service_type_id': service_type.id,
                'description': 'Test line',
                'quantity': 1,
                'unit_price': price,
            })
        booking.invalidate_recordset()
        return booking

    def _lines(self, booking=None, line_type=None):
        domain = [('wallet_id', '=', self.wallet.id)]
        if booking is not None:
            domain.append(('booking_id', '=', booking.id))
        if line_type:
            domain.append(('line_type', '=', line_type))
        return self.Line.search(domain)

    # -- tests -----------------------------------------------------------
    def test_topup_increases_balance(self):
        self._topup(5000)
        self.assertEqual(self.wallet.balance, 5000)
        self.assertEqual(len(self._lines(line_type='topup')), 1)

    def test_settlement_increases_balance(self):
        self._topup(700, line_type='settlement')
        self.assertEqual(self.wallet.balance, 700)
        self.assertEqual(len(self._lines(line_type='settlement')), 1)

    def test_confirm_draws_transport_only_and_commission(self):
        self._topup(5000)
        booking = self._booking(
            [(self.transport_type, 1000), (self.hotel_type, 500)],
            carrier=self.carrier)
        booking.action_confirm()
        self.assertEqual(booking.state, 'confirmed')
        draws = self._lines(booking, 'booking_draw')
        commissions = self._lines(booking, 'commission')
        self.assertEqual(len(draws), 1)
        self.assertEqual(draws.amount, -1000)
        self.assertEqual(len(commissions), 1)
        self.assertEqual(commissions.amount, 100)
        # 5000 top-up - 1000 draw + 100 commission
        self.assertEqual(self.wallet.balance, 4100)

    def test_confirm_is_idempotent(self):
        booking = self._booking(
            [(self.transport_type, 300)], carrier=self.carrier)
        booking.action_confirm()
        booking.action_confirm()
        booking._wallet_draw_on_confirm()
        self.assertEqual(len(self._lines(booking, 'booking_draw')), 1)
        self.assertEqual(len(self._lines(booking, 'commission')), 1)
        self.assertEqual(self.wallet.balance, -300 + 30)

    def test_cancel_reverses_to_pre_booking_balance(self):
        self._topup(2000)
        booking = self._booking(
            [(self.transport_type, 1000)], carrier=self.carrier)
        booking.action_confirm()
        self.assertEqual(self.wallet.balance, 2000 - 1000 + 100)
        booking.action_cancel()
        self.assertEqual(booking.state, 'cancelled')
        reversals = self._lines(booking, 'reversal')
        self.assertEqual(len(reversals), 2)
        self.assertEqual(self.wallet.balance, 2000)
        # Original movements are still there — nothing was deleted.
        self.assertEqual(len(self._lines(booking, 'booking_draw')), 1)
        self.assertEqual(len(self._lines(booking, 'commission')), 1)
        # A second cancel must not reverse twice.
        booking._wallet_reverse_on_cancel()
        self.assertEqual(len(self._lines(booking, 'reversal')), 2)
        self.assertEqual(self.wallet.balance, 2000)

    def test_missing_wallet_blocks_confirmation(self):
        other_carrier = self.env['res.partner'].create({
            'name': 'Carrier Without Wallet', 'is_company': True,
            'supplier_rank': 1,
        })
        booking = self._booking(
            [(self.transport_type, 100)], carrier=other_carrier)
        with self.assertRaises(UserError) as ctx:
            booking.action_confirm()
        self.assertIn('wallet', str(ctx.exception).lower())
        self.assertEqual(booking.state, 'draft')

    def test_missing_carrier_blocks_confirmation(self):
        booking = self._booking([(self.transport_type, 100)])
        with self.assertRaises(UserError):
            booking.action_confirm()
        self.assertEqual(booking.state, 'draft')

    def test_non_transport_booking_needs_no_wallet(self):
        booking = self._booking(
            [(self.hotel_type, 800)], service_type=self.hotel_type)
        booking.action_confirm()
        self.assertEqual(booking.state, 'confirmed')
        self.assertEqual(len(self._lines(booking)), 0)

    def test_ledger_is_immutable(self):
        self._topup(100)
        line = self._lines(line_type='topup')[0]
        with self.assertRaises(UserError):
            line.write({'note': 'tampered'})
        with self.assertRaises(UserError):
            line.unlink()
        self.assertEqual(self.wallet.balance, 100)

    def test_zero_amount_line_rejected(self):
        with self.assertRaises(ValidationError):
            self.Line.create({
                'wallet_id': self.wallet.id, 'line_type': 'topup',
                'amount': 0,
            })

    def test_one_wallet_per_carrier_per_company(self):
        with mute_logger('odoo.sql_db'):
            with self.assertRaises(IntegrityError):
                with self.env.cr.savepoint():
                    self.Wallet.create({
                        'carrier_id': self.carrier.id,
                        'company_id': self.company.id,
                    })

    def test_balance_always_equals_ledger_sum(self):
        self._topup(1500)
        booking = self._booking(
            [(self.transport_type, 400)], carrier=self.carrier)
        booking.action_confirm()
        self._topup(250, line_type='settlement')
        booking.action_cancel()
        self.wallet.invalidate_recordset()
        ledger_sum = sum(self.wallet.line_ids.mapped('amount'))
        self.assertEqual(self.wallet.balance, ledger_sum)
        self.assertEqual(self.wallet.balance, 1500 + 250)

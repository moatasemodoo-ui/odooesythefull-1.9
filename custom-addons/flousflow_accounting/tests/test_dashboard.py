# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
from datetime import timedelta

from odoo import fields
from odoo.tests.common import TransactionCase


class TestDashboard(TransactionCase):

    def test_dashboard_defaults(self):
        dashboard = self.env['flousflow.account.dashboard'].create({})
        self.assertTrue(dashboard)
        # Fields must be populated (at least company_id)
        self.assertTrue(dashboard.company_id)
        # net profit should be a number
        self.assertIsInstance(dashboard.net_profit, float)

    def test_dashboard_refresh(self):
        dashboard = self.env['flousflow.account.dashboard'].create({})
        dashboard.action_refresh()
        self.assertTrue(dashboard.company_id)

    def test_action_open_returns_persisted_record(self):
        # The menu opens the dashboard through action_open so the
        # embedded journal-card kanban buttons get real line ids.
        action = self.env['flousflow.account.dashboard'].action_open()
        self.assertEqual(action['res_model'], 'flousflow.account.dashboard')
        record = self.env['flousflow.account.dashboard'].browse(
            action['res_id'])
        self.assertTrue(record.exists())
        for card in record.journal_card_ids:
            self.assertTrue(card.id)
            self.assertTrue(card.journal_id)


class TestDashboardJournalCards(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        account_model = cls.env['account.account']
        cls.bank_account = account_model.create({
            'name': 'Test Card Bank', 'code': 'TCBANK1',
            'account_type': 'asset_cash', 'company_ids': [cls.company.id],
        })
        cls.contra_account = account_model.search(
            [('account_type', '=', 'income'),
             ('company_ids', 'in', cls.company.id)], limit=1) or \
            account_model.create({
                'name': 'Test Card Income', 'code': 'TCINC1',
                'account_type': 'income', 'company_ids': [cls.company.id],
            })
        cls.journal = cls.env['account.journal'].create({
            'name': 'Test Card Journal', 'code': 'TCJ',
            'type': 'bank', 'company_id': cls.company.id,
            'default_account_id': cls.bank_account.id,
        })

    def _post(self, days_ago, amount):
        """Post a balanced move on the bank account `days_ago` days ago."""
        today = fields.Date.today()
        lines = [
            (0, 0, {'account_id': self.bank_account.id,
                    'debit': amount if amount > 0 else 0.0,
                    'credit': -amount if amount < 0 else 0.0}),
            (0, 0, {'account_id': self.contra_account.id,
                    'debit': -amount if amount < 0 else 0.0,
                    'credit': amount if amount > 0 else 0.0}),
        ]
        move = self.env['account.move'].create({
            'journal_id': self.journal.id,
            'date': today - timedelta(days=days_ago),
            'line_ids': lines,
        })
        move.action_post()
        return move

    def test_journal_card_values(self):
        self._post(40, 1000.0)    # opening balance (before the window)
        self._post(25, 5000.0)
        self._post(10, -1500.0)
        self._post(0, 200.0)
        dashboard = self.env['flousflow.account.dashboard']
        cards = dashboard._journal_card_values(self.company)
        card = next(c for c in cards if c['journal_id'] == self.journal.id)
        # balance = every posted line; activity = last-30-days turnover
        self.assertAlmostEqual(card['balance'], 4700.0)
        self.assertAlmostEqual(card['activity_30d'], 6700.0)
        self.assertTrue(card['is_bank'])
        self.assertIn('<svg', card['spark_svg'])
        self.assertIn('<path', card['spark_svg'])
        # the stroke is a smooth Bezier curve, not straight segments
        self.assertIn(' C', card['spark_svg'])
        self.assertNotIn('polyline', card['spark_svg'])

    def test_sparkline_series_shape(self):
        self._post(25, 5000.0)
        self._post(10, -1500.0)
        dashboard = self.env['flousflow.account.dashboard'].create({})
        card = dashboard.journal_card_ids.filtered(
            lambda c: c.journal_id == self.journal)
        self.assertTrue(card, 'journal card must be built by default_get')
        self.assertAlmostEqual(card.balance, 3500.0)
        self.assertAlmostEqual(card.activity_30d, 6500.0)
        # the smooth stroke carries one Bezier segment per day-to-day
        # step of the 30-day window: 30 anchors -> 29 curve segments
        stroke = card.spark_svg.split('<path')[-1]
        self.assertEqual(stroke.count(' C'), 29)

    def test_sparkline_flat_series(self):
        dashboard = self.env['flousflow.account.dashboard']
        svg = dashboard._sparkline_svg([42.0] * 30)
        self.assertIn('<svg', svg)
        stroke = svg.split('<path')[-1].split('d="')[1].split('"')[0]
        pairs = stroke.replace('M', ' ').replace('C', ' ').split()
        self.assertEqual(len(pairs), 1 + 29 * 3)
        # flat series: every anchor and control point sits at mid-height
        self.assertTrue(all(p.endswith(',42.0') for p in pairs))

    def test_sparkline_smooth_curve(self):
        dashboard = self.env['flousflow.account.dashboard']
        svg = dashboard._sparkline_svg(
            [0.0, 10.0, 4.0, 18.0, 7.0, 22.0, 12.0])
        self.assertNotIn('polyline', svg)
        stroke = svg.split('<path')[-1].split('d="')[1].split('"')[0]
        # 7 anchors -> 6 cubic segments, starting on the first anchor
        self.assertEqual(stroke.count(' C'), 6)
        self.assertTrue(stroke.startswith('M0.0,'))

    def test_card_actions(self):
        dashboard = self.env['flousflow.account.dashboard'].create({})
        card = dashboard.journal_card_ids.filtered(
            lambda c: c.journal_id == self.journal)
        if not card:
            self.skipTest('no card for the test journal')
        action = card.action_transactions()
        self.assertEqual(action['res_model'], 'account.move.line')
        self.assertIn(('journal_id', '=', self.journal.id), action['domain'])
        action = card.action_configure()
        self.assertEqual(action['res_model'], 'account.journal')
        self.assertEqual(action['res_id'], self.journal.id)

# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
from odoo.tests.common import TransactionCase

WALLET_CODES = ('JWL', 'ONC', 'FLS', 'JIB')


class TestEwalletJournals(TransactionCase):
    """Ready-made e-wallet journals: created once, never duplicated."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.setup_model = cls.env['flousflow.ewallet.setup']
        cls.Journal = cls.env['account.journal']

    def _wallets(self):
        return self.Journal.search([
            ('code', 'in', WALLET_CODES),
            ('company_id', '=', self.company.id)], order='code')

    def test_wallets_created_with_own_liquidity_accounts(self):
        self.setup_model.ensure_all(self.company)
        wallets = self._wallets()
        self.assertEqual(len(wallets), 4)
        self.assertEqual(set(wallets.mapped('code')), set(WALLET_CODES))
        for journal in wallets:
            self.assertEqual(journal.type, 'bank')
            self.assertTrue(journal.default_account_id)
            self.assertEqual(
                journal.default_account_id.account_type, 'asset_cash')
        # Each wallet owns a DISTINCT liquidity account.
        accounts = wallets.mapped('default_account_id')
        self.assertEqual(len(accounts), 4)

    def test_ensure_is_idempotent(self):
        self.setup_model.ensure_all(self.company)
        first_ids = self._wallets().ids
        self.setup_model.ensure_all(self.company)
        self.setup_model.ensure_all(self.company)
        wallets = self._wallets()
        self.assertEqual(len(wallets), 4)
        self.assertEqual(wallets.ids, first_ids)

    def test_wallets_appear_on_dashboard_cards(self):
        self.setup_model.ensure_all(self.company)
        dashboard = self.env['flousflow.account.dashboard'].create({})
        card_codes = dashboard.journal_card_ids.mapped('journal_id.code')
        for code in WALLET_CODES:
            self.assertIn(code, card_codes)

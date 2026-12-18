# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
"""Ready-made Yemeni e-wallet journals (owner order 2026-11-28:
«نعم جهزها جهز النظام كامل» — prepare the e-wallets, prepare the
whole system).

Every configured company gets the four common e-wallets as BANK
journals, each with its OWN liquidity account:

    «محفظة كريمي جوالي»  (JWL — Kuraimi Jawali)
    «محفظة ون كاش»       (ONC — One Cash)
    «محفظة فلوس»         (FLS — Flous)
    «محفظة جيب»          (JIB — Jaib)

Find-or-create per company — the same proven pattern as
carpentry_workshop's workshop setup.  Creating a bank journal
through the ORM auto-creates its liquidity account under the
company's bank account code prefix (1014xx on the generic charts),
so every wallet owns a distinct account in the 101xxx liquidity
series and codes can never clash.  The payment method lines use
the direct pattern (their outstanding account IS the journal's
liquidity account), so a receipt into a wallet lands on its
balance — and on its accounting-dashboard card — immediately,
without waiting for a statement reconciliation.

Idempotent: re-running (install, upgrade, chart reload) never
duplicates a wallet and never deletes anything.  A company that
already has a journal with one of these codes keeps it as is.
After creation the journals are ordinary per-company
configuration: the owner can rename or remove them freely.
"""
from odoo import api, models

WALLETS = (
    ('محفظة كريمي جوالي', 'JWL'),
    ('محفظة ون كاش', 'ONC'),
    ('محفظة فلوس', 'FLS'),
    ('محفظة جيب', 'JIB'),
)


class FlousflowEwalletSetup(models.AbstractModel):
    _name = 'flousflow.ewallet.setup'
    _description = 'إعداد المحافظ الإلكترونية الجاهزة'

    @api.model
    def _ensure_wallet(self, company, name, code):
        Journal = self.env['account.journal']
        journal = Journal.search([
            ('code', '=', code),
            ('type', '=', 'bank'),
            ('company_id', '=', company.id)], limit=1)
        if not journal:
            journal = Journal.create({
                'name': name,
                'code': code,
                'type': 'bank',
                'company_id': company.id,
            })
        # Direct pattern (as the carpentry wallet): receipts and
        # payments post straight onto the journal's liquidity
        # account, so the wallet balance — and its dashboard
        # card — is current the moment a payment is posted.
        if journal.default_account_id:
            method_lines = journal.inbound_payment_method_line_ids \
                + journal.outbound_payment_method_line_ids
            for line in method_lines:
                if line.payment_account_id != journal.default_account_id:
                    line.payment_account_id = journal.default_account_id
        return journal

    @api.model
    def ensure_wallets(self, company):
        """Return the company's four e-wallet journals."""
        return [self._ensure_wallet(company, name, code)
                for name, code in WALLETS]

    @api.model
    def ensure_all(self, company):
        self.ensure_wallets(company)

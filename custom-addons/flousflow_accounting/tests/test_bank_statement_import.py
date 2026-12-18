# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting — Phase 3A bank statement import tests.
import base64
import io

import openpyxl

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class TestBankStatementImport(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.partner_a
        cls.bank_journal = cls.company_data['default_journal_bank']
        cls.revenue = cls.company_data['default_account_revenue']

    def _invoice(self, amount, ref):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_date': fields.Date.from_string('2026-01-10'),
            'payment_reference': ref,
            'invoice_line_ids': [Command.create({
                'name': ref,
                'quantity': 1,
                'price_unit': amount,
                'account_id': self.revenue.id,
            })],
        })
        invoice.action_post()
        return invoice

    def _wizard(self, content_bytes, filename):
        return self.env['flousflow.bank.statement.import'].create({
            'journal_id': self.bank_journal.id,
            'file': base64.b64encode(content_bytes),
            'filename': filename,
        })

    def test_csv_import_auto_matches_exact_line(self):
        invoice = self._invoice(250, 'IMP-250')
        csv_content = (
            'Date,Reference,Amount,Partner\n'
            '2026-01-12,IMP-250,250,%s\n'
            '2026-01-13,UNKNOWN-999,75,\n'
        ) % self.partner.name
        wizard = self._wizard(csv_content.encode('utf-8'), 'statement.csv')
        wizard.action_import()

        self.assertTrue(wizard.statement_id)
        self.assertEqual(wizard.imported_count, 2)
        self.assertEqual(wizard.matched_count, 1)
        lines = wizard.statement_id.line_ids
        self.assertEqual(len(lines), 2)
        matched = lines.filtered(lambda line: line.payment_ref == 'IMP-250')
        self.assertTrue(matched.is_reconciled)
        self.assertTrue(invoice.payment_state in ('paid', 'in_payment'))
        unmatched = lines.filtered(
            lambda line: line.payment_ref == 'UNKNOWN-999')
        self.assertFalse(unmatched.is_reconciled)

    def test_xlsx_import(self):
        self._invoice(180, 'IMP-XLSX-180')
        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.append(['Date', 'Reference', 'Amount', 'Partner'])
        sheet.append(['2026-01-12', 'IMP-XLSX-180', 180, self.partner.name])
        buffer = io.BytesIO()
        workbook.save(buffer)
        wizard = self._wizard(buffer.getvalue(), 'statement.xlsx')
        wizard.action_import()

        self.assertTrue(wizard.statement_id)
        self.assertEqual(wizard.imported_count, 1)
        self.assertEqual(wizard.matched_count, 1)
        self.assertTrue(wizard.statement_id.line_ids.is_reconciled)

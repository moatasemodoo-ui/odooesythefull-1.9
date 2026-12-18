# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting — Phase 3A report-suite tests.
#
# Fixture story (all amounts in company currency, period 2026-Q1):
#   * Invoice A: 1000 on 2026-01-10, due 2026-02-09 (partner_a)
#   * Invoice B:  500 on 2026-03-05, due 2026-03-05 (partner_a)
#   * Payment entry: 400 cash on 2026-03-10, reconciled against A
# Expected results as of 2026-03-31:
#   receivable balance 1100 (A residual 600 aged 31-60, B 500 aged 1-30),
#   revenue 1500, cash 400.
from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class TestReportSuitePhase3A(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # A dedicated partner WITHOUT a payment term: partner_a carries
        # the "immediate" term, which would override the explicit
        # invoice due dates these aged-bucket assertions rely on.
        cls.partner = cls.env['res.partner'].create({
            'name': 'Phase 3A Report Partner',
            'property_account_receivable_id':
                cls.company_data['default_account_receivable'].id,
            'property_account_payable_id':
                cls.company_data['default_account_payable'].id,
        })
        # Use the test company's own chart accounts from company_data
        # (account.account has no company_id field in Odoo 19, and an
        # unscoped search could return another company's account).
        cls.receivable = cls.company_data['default_account_receivable']
        cls.cash = cls.company_data[
            'default_journal_bank'].default_account_id
        cls.expense = cls.company_data['default_account_expense']
        cls.revenue = cls.company_data['default_account_revenue']

    # ------------------------------------------------------------- helpers
    def _invoice(self, amount, date, due):
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_date': fields.Date.from_string(date),
            'invoice_date_due': fields.Date.from_string(due),
            'invoice_line_ids': [Command.create({
                'name': 'Report suite item',
                'quantity': 1,
                'price_unit': amount,
                'account_id': self.revenue.id,
            })],
        })
        invoice.action_post()
        return invoice

    def _fixtures(self):
        invoice_a = self._invoice(1000, '2026-01-10', '2026-02-09')
        invoice_b = self._invoice(500, '2026-03-05', '2026-03-05')
        payment = self.env['account.move'].create({
            'move_type': 'entry',
            # Posted in the bank journal so the Cash & Bank Book has
            # content (it only lists bank/cash journals).
            'journal_id': self.company_data['default_journal_bank'].id,
            'date': fields.Date.from_string('2026-03-10'),
            'line_ids': [
                Command.create({
                    'name': 'Partial payment A',
                    'account_id': self.cash.id,
                    'partner_id': self.partner.id,
                    'debit': 400,
                }),
                Command.create({
                    'name': 'Partial payment A',
                    'account_id': self.receivable.id,
                    'partner_id': self.partner.id,
                    'credit': 400,
                }),
            ],
        })
        payment.action_post()
        receivable_a = invoice_a.line_ids.filtered(
            lambda line: line.account_id == self.receivable)
        payment_line = payment.line_ids.filtered(
            lambda line: line.account_id == self.receivable)
        (receivable_a + payment_line).reconcile()
        return invoice_a, invoice_b, payment

    def _report(self, report_type, **kwargs):
        vals = {
            'report_type': report_type,
            'company_id': self.env.company.id,
            'date_from': '2026-01-01',
            'date_to': '2026-03-31',
        }
        vals.update(kwargs)
        report = self.env['flousflow.account.report'].create(vals)
        report.action_generate()
        return report

    def _by_code(self, report, code):
        return report.line_ids.filtered(lambda line: line.code == code)

    # --------------------------------------------------------------- tests
    def test_trial_balance_self_check(self):
        self._fixtures()
        report = self._report('trial_balance')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        line = report.line_ids.filtered(
            lambda item: item.account_id == self.receivable)
        self.assertAlmostEqual(line.closing_balance, 1100)

    def test_balance_sheet_balances(self):
        self._fixtures()
        report = self._report('balance_sheet')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        total_assets = self._by_code(report, 'total_assets')
        self.assertTrue(total_assets)
        # Cash 400 + receivable 1100.
        self.assertAlmostEqual(total_assets.balance, 1500)

    def test_profit_loss_net_profit(self):
        self._fixtures()
        report = self._report('profit_loss')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        self.assertAlmostEqual(
            self._by_code(report, 'net_profit').balance, 1500)

    def test_general_ledger_drilldown_totals(self):
        self._fixtures()
        report = self._report('general_ledger')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        details = report.line_ids.filtered(
            lambda line: line.move_id
            and line.account_id == self.receivable)
        self.assertAlmostEqual(sum(details.mapped('debit')), 1500)
        self.assertAlmostEqual(sum(details.mapped('credit')), 400)

    def test_aged_receivable_buckets(self):
        self._fixtures()
        report = self._report('aged_receivable')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        # Single aged reports emit one summary line per partner (the
        # is_total flag is only used for the combined report subtotals).
        partner_line = report.line_ids.filtered(
            lambda line: line.partner_id == self.partner)
        self.assertTrue(partner_line)
        self.assertAlmostEqual(partner_line.balance, 1100)
        self.assertAlmostEqual(partner_line.bucket_31_60, 600)
        self.assertAlmostEqual(partner_line.bucket_1_30, 500)

    def test_aged_partner_balance_combined(self):
        self._fixtures()
        report = self._report('aged_partner_balance')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        self.assertAlmostEqual(
            self._by_code(report, 'total_receivable').balance, 1100)

    def test_open_items(self):
        self._fixtures()
        report = self._report('open_items')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        details = report.line_ids.filtered(lambda line: line.move_id)
        self.assertEqual(
            sorted(round(line.balance, 2) for line in details),
            [500.0, 600.0])

    def test_partner_statement_running_balance(self):
        self._fixtures()
        report = self._report(
            'customer_statement', partner_ids=[Command.set(self.partner.ids)])
        self.assertEqual(report.check_status, 'ok', report.check_details)
        details = report.line_ids.filtered(lambda line: line.move_id)
        last = details.sorted('sequence')[-1]
        self.assertAlmostEqual(last.running_balance, 1100)

    def test_day_book_and_cash_bank_book(self):
        self._fixtures()
        for report_type in ('day_book', 'cash_bank_book'):
            report = self._report(report_type)
            self.assertEqual(
                report.check_status, 'ok',
                '%s: %s' % (report_type, report.check_details))
            self.assertTrue(report.line_ids)

    def test_cash_flow_operating(self):
        self._fixtures()
        report = self._report('cash_flow')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        self.assertAlmostEqual(
            self._by_code(report, 'operating').balance, 400)
        self.assertAlmostEqual(
            self._by_code(report, 'opening_cash').balance, 0)
        self.assertAlmostEqual(
            self._by_code(report, 'closing_cash').balance, 400)

    def test_cash_flow_classification_rule(self):
        self._fixtures()
        expense_payment = self.env['account.move'].create({
            'move_type': 'entry',
            'date': fields.Date.from_string('2026-03-15'),
            'line_ids': [
                Command.create({
                    'name': 'Cash expense',
                    'account_id': self.expense.id,
                    'debit': 200,
                }),
                Command.create({
                    'name': 'Cash expense',
                    'account_id': self.cash.id,
                    'credit': 200,
                }),
            ],
        })
        expense_payment.action_post()
        # Without a rule the expense outflow is operating: 400 - 200 = 200.
        report = self._report('cash_flow')
        self.assertAlmostEqual(
            self._by_code(report, 'operating').balance, 200)
        self.assertAlmostEqual(
            self._by_code(report, 'investing').balance, 0)
        # A company rule reclassifies expense counterparts to investing.
        self.env['flousflow.account.cashflow.classification'].create({
            'name': 'Expenses are investing (test)',
            'section': 'investing',
            'account_type': 'expense',
        })
        report = self._report('cash_flow')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        self.assertAlmostEqual(
            self._by_code(report, 'operating').balance, 400)
        self.assertAlmostEqual(
            self._by_code(report, 'investing').balance, -200)

    def test_followup_send_statements_posts_attachment(self):
        self._fixtures()
        wizard = self.env['flousflow.account.followup.wizard'].create({
            'company_id': self.env.company.id,
            'date': '2026-03-31',
        })
        result = wizard.action_send_statements()
        self.assertEqual(result['tag'], 'display_notification')
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('mimetype', '=', 'application/pdf'),
        ], limit=1)
        self.assertTrue(attachment)
        message = self.env['mail.message'].search([
            ('model', '=', 'res.partner'),
            ('res_id', '=', self.partner.id),
            ('attachment_ids', 'in', attachment.ids),
        ], limit=1)
        self.assertTrue(message)

    def test_tax_report_with_net_position(self):
        tax = self.env['account.tax'].create({
            'name': 'FF VAT 15% (Phase 3A test)',
            'type_tax_use': 'sale',
            'amount_type': 'percent',
            'amount': 15.0,
            'company_id': self.env.company.id,
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_date': fields.Date.from_string('2026-01-10'),
            'invoice_line_ids': [Command.create({
                'name': 'Taxed item',
                'quantity': 1,
                'price_unit': 1000,
                'account_id': self.revenue.id,
                'tax_ids': [Command.set(tax.ids)],
            })],
        })
        invoice.action_post()
        report = self._report('tax_report')
        self.assertEqual(report.check_status, 'ok', report.check_details)
        tax_line = report.line_ids.filtered(
            lambda line: line.tax_id == tax)
        self.assertTrue(tax_line)
        self.assertAlmostEqual(tax_line.tax_base_amount, 1000)
        self.assertAlmostEqual(tax_line.balance, 150)
        self.assertAlmostEqual(
            self._by_code(report, 'net_tax').balance, 150)

# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting — Phase 3A budget-vs-actual report tests.
import base64
import io

import openpyxl

from odoo import Command, fields
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


class TestBudgetReportPhase3A(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.partner_a
        cls.revenue = cls.company_data['default_account_revenue']

    def _budget_with_actual(self):
        budget = self.env['flousflow.account.budget'].create({
            'name': 'Phase 3A Budget',
            'date_from': '2026-01-01',
            'date_to': '2026-12-31',
            'line_ids': [Command.create({
                'account_ids': [Command.set(self.revenue.ids)],
                'date_from': '2026-01-01',
                'date_to': '2026-12-31',
                'planned_amount': 1000,
            })],
        })
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'invoice_date': fields.Date.from_string('2026-02-01'),
            'invoice_line_ids': [Command.create({
                'name': 'Actual revenue',
                'quantity': 1,
                'price_unit': 300,
                'account_id': self.revenue.id,
            })],
        })
        invoice.action_post()
        return budget

    def test_report_rows_variance(self):
        budget = self._budget_with_actual()
        rows = budget._get_report_rows()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertAlmostEqual(row['planned'], 1000)
        self.assertAlmostEqual(row['actual'], 300)
        self.assertAlmostEqual(row['variance'], -700)
        totals = budget._get_report_totals(rows)
        self.assertAlmostEqual(totals['planned'], 1000)
        self.assertAlmostEqual(totals['actual'], 300)

    def test_export_xlsx_real_numbers(self):
        budget = self._budget_with_actual()
        action = budget.action_export_budget_xlsx()
        self.assertEqual(action['type'], 'ir.actions.act_url')
        attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'flousflow.account.budget'),
            ('res_id', '=', budget.id),
        ], order='id desc', limit=1)
        self.assertTrue(attachment)
        workbook = openpyxl.load_workbook(
            io.BytesIO(base64.b64decode(attachment.datas)))
        sheet = workbook.active
        values = [cell.value for row in sheet.iter_rows() for cell in row]
        self.assertIn(1000, values)
        self.assertIn(300, values)

    def test_print_pdf(self):
        budget = self._budget_with_actual()
        # Odoo skips real PDF rendering while tests run unless
        # force_report_rendering is set (ir_actions_report.py).
        pdf, _filetype = self.env['ir.actions.report'].with_context(
            force_report_rendering=True)._render_qweb_pdf(
                'flousflow_accounting.action_report_budget_vs_actual',
                budget.ids)
        self.assertTrue(pdf.startswith(b'%PDF'))

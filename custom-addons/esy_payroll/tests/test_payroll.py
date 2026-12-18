# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


# post_install: contracts reference employees/companies whose creation
# touches partner/account fields registered by other modules.
@tagged('post_install', '-at_install')
class TestEsyPayroll(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Contract = cls.env['esy.payroll.contract']
        cls.Run = cls.env['esy.payroll.run']
        cls.Payslip = cls.env['esy.payroll.payslip']
        company = cls.env.company

        Account = cls.env['account.account']
        cls.expense_account = Account.create({
            'name': 'Salaries Expense Test',
            'code': '640000',
            'account_type': 'expense',
        })
        cls.payable_account = Account.create({
            'name': 'Salaries Payable Test',
            'code': '421000',
            'account_type': 'liability_payable',
            'reconcile': True,
        })
        cls.deduction_account = Account.create({
            'name': 'Payroll Deductions Test',
            'code': '422000',
            'account_type': 'liability_current',
        })
        cls.journal = cls.env['account.journal'].create({
            'name': 'Payroll Test Journal',
            'code': 'PAYT',
            'type': 'general',
        })
        company.write({
            'esy_payroll_journal_id': cls.journal.id,
            'esy_payroll_expense_account_id': cls.expense_account.id,
            'esy_payroll_payable_account_id': cls.payable_account.id,
            'esy_payroll_deduction_account_id': cls.deduction_account.id,
        })

        cls.employee = cls.env['hr.employee'].create({
            'name': 'موظف الاختبار',
        })
        cls.contract = cls.Contract.create({
            'employee_id': cls.employee.id,
            'company_id': company.id,
            'monthly_wage': 3000.0,
            'allowance_line_ids': [
                (0, 0, {
                    'name': 'Transport Allowance',
                    'kind': 'earning',
                    'calc_type': 'fixed',
                    'amount': 200.0,
                }),
                (0, 0, {
                    'name': 'Performance Bonus',
                    'kind': 'earning',
                    'calc_type': 'percent',
                    'rate': 10.0,
                    'percent_base': 'gross',
                }),
            ],
            'deduction_line_ids': [
                (0, 0, {
                    'name': 'Income Tax',
                    'kind': 'deduction',
                    'calc_type': 'percent',
                    'rate': 10.0,
                    'percent_base': 'wage',
                }),
                (0, 0, {
                    'name': 'Loan Installment',
                    'kind': 'deduction',
                    'calc_type': 'fixed',
                    'amount': 50.0,
                }),
            ],
        })
        cls.payroll_run = cls.Run.create({
            'company_id': company.id,
            'year': 2026,
            'month': '11',
        })

    def _generate(self):
        self.payroll_run.action_generate_payslips()
        return self.payroll_run.payslip_ids

    def test_payslip_computation(self):
        """Net = gross − deductions, incl. percentage lines.

        wage 3000 + fixed 200 = 3200 base; bonus 10% of that = 320;
        gross = 3520. Tax 10% of wage = 300; loan 50; net = 3170.
        """
        payslips = self._generate()
        self.assertEqual(len(payslips), 1)
        payslip = payslips[0]
        # Amounts are keyed by origin / contract line, not by name: line
        # names are generated in the user's language (e.g. Arabic on a DB
        # initialized with ar_001), amounts are the invariant.
        wage = payslip.line_ids.filtered(lambda l: l.origin == 'wage')
        self.assertEqual(wage.amount, 3000.0)
        by_contract_line = {
            line.contract_line_id.id: line.amount
            for line in payslip.line_ids if line.contract_line_id}
        fixed_earn = self.contract.allowance_line_ids.filtered(
            lambda l: l.calc_type == 'fixed')
        pct_earn = self.contract.allowance_line_ids.filtered(
            lambda l: l.calc_type == 'percent')
        pct_ded = self.contract.deduction_line_ids.filtered(
            lambda l: l.calc_type == 'percent')
        fixed_ded = self.contract.deduction_line_ids.filtered(
            lambda l: l.calc_type == 'fixed')
        self.assertEqual(by_contract_line[fixed_earn.id], 200.0)
        # 10% of gross-before-bonus = 10% of 3200
        self.assertEqual(by_contract_line[pct_earn.id], 320.0)
        # 10% of wage
        self.assertEqual(by_contract_line[pct_ded.id], 300.0)
        self.assertEqual(by_contract_line[fixed_ded.id], 50.0)
        self.assertEqual(payslip.gross_amount, 3520.0)
        self.assertEqual(payslip.deduction_amount, 350.0)
        self.assertEqual(payslip.net_amount, 3170.0)
        self.assertEqual(self.payroll_run.total_gross, 3520.0)
        self.assertEqual(self.payroll_run.total_deduction, 350.0)
        self.assertEqual(self.payroll_run.total_net, 3170.0)

    def test_zero_rate_is_zero(self):
        """A percentage line with the default rate 0 yields 0 — the
        system ships no statutory rate of its own."""
        contract = self.Contract.create({
            'employee_id': self.env['hr.employee'].create(
                {'name': 'موظف ثانٍ'}).id,
            'company_id': self.env.company.id,
            'monthly_wage': 1000.0,
            'deduction_line_ids': [(0, 0, {
                'name': 'Insurance',
                'kind': 'deduction',
                'calc_type': 'percent',
            })],
        })
        run = self.Run.create({
            'company_id': self.env.company.id, 'year': 2026, 'month': '10'})
        run.action_generate_payslips()
        payslip = run.payslip_ids.filtered(
            lambda p: p.contract_id == contract)
        self.assertEqual(payslip.deduction_amount, 0.0)
        self.assertEqual(payslip.net_amount, 1000.0)

    def test_inactive_and_uncovered_contracts_skipped(self):
        employee2 = self.env['hr.employee'].create({'name': 'موظف ثالث'})
        self.Contract.create({
            'employee_id': employee2.id,
            'company_id': self.env.company.id,
            'monthly_wage': 500.0,
            'active': False,
        })
        employee3 = self.env['hr.employee'].create({'name': 'موظف رابع'})
        self.Contract.create({
            'employee_id': employee3.id,
            'company_id': self.env.company.id,
            'monthly_wage': 500.0,
            'date_start': '2027-01-01',
        })
        payslips = self._generate()
        self.assertEqual(
            payslips.mapped('employee_id'), self.employee)

    def test_journal_entry_balanced(self):
        """Run totals must equal the journal entry debit/credit."""
        self._generate()
        self.payroll_run.action_confirm()
        move = self.payroll_run.move_id
        self.assertTrue(move)
        self.assertEqual(move.state, 'posted')
        self.assertEqual(move.journal_id, self.journal)
        debit = sum(move.line_ids.mapped('debit'))
        credit = sum(move.line_ids.mapped('credit'))
        self.assertEqual(debit, credit)
        self.assertEqual(debit, self.payroll_run.total_gross)
        by_account = {}
        for line in move.line_ids:
            by_account.setdefault(line.account_id.id, [0.0, 0.0])
            by_account[line.account_id.id][0] += line.debit
            by_account[line.account_id.id][1] += line.credit
        self.assertEqual(
            by_account[self.expense_account.id], [3520.0, 0.0])
        self.assertEqual(
            by_account[self.payable_account.id], [0.0, 3170.0])
        self.assertEqual(
            by_account[self.deduction_account.id], [0.0, 350.0])
        self.assertEqual(self.payroll_run.state, 'confirmed')

    def test_state_flow_and_lock(self):
        payslip = self._generate()[0]
        line = payslip.line_ids[0]
        # Manual adjustment while draft is allowed.
        line.write({'amount': 3100.0})
        self.assertEqual(payslip.gross_amount, 3620.0)
        self.payroll_run.action_confirm()
        self.assertEqual(payslip.state, 'confirmed')
        with self.assertRaises(UserError):
            line.write({'amount': 1.0})
        with self.assertRaises(UserError):
            payslip.write({'note': 'too late'})
        with self.assertRaises(UserError):
            payslip.line_ids.create({
                'payslip_id': payslip.id, 'name': 'Late',
                'kind': 'earning', 'amount': 1.0})
        self.payroll_run.action_mark_paid()
        self.assertEqual(self.payroll_run.state, 'paid')
        self.assertEqual(payslip.state, 'paid')
        self.assertTrue(self.payroll_run.paid_date)
        with self.assertRaises(UserError):
            self.payroll_run.action_cancel()

    def test_cancel_confirmed_run_removes_move(self):
        self._generate()
        self.payroll_run.action_confirm()
        move = self.payroll_run.move_id
        self.assertTrue(move)
        self.payroll_run.action_cancel()
        self.assertEqual(self.payroll_run.state, 'cancelled')
        self.assertFalse(self.payroll_run.move_id)
        self.assertFalse(move.exists())
        self.payroll_run.action_back_to_draft()
        self.assertEqual(self.payroll_run.state, 'draft')

    def test_multi_company_isolation(self):
        company_b = self.env['res.company'].create({'name': 'شركة ب'})
        employee_b = self.env['hr.employee'].create({
            'name': 'موظف الشركة ب', 'company_id': company_b.id})
        self.Contract.create({
            'employee_id': employee_b.id,
            'company_id': company_b.id,
            'monthly_wage': 900.0,
        })
        run_b = self.Run.create({
            'company_id': company_b.id, 'year': 2026, 'month': '11'})
        run_b.action_generate_payslips()
        self.assertEqual(len(run_b.payslip_ids), 1)

        user_a = self.env['res.users'].create({
            'name': 'مسؤول رواتب أ',
            'login': 'payroll_user_a',
            'company_id': self.env.company.id,
            'company_ids': [(6, 0, [self.env.company.id])],
            'group_ids': [(4, self.env.ref('hr.group_hr_manager').id)],
        })
        payslips_a = self.Payslip.with_user(user_a).with_context(
            allowed_company_ids=[self.env.company.id]).search([])
        self.assertNotIn(run_b.payslip_ids[0], payslips_a)
        runs_a = self.Run.with_user(user_a).with_context(
            allowed_company_ids=[self.env.company.id]).search([])
        self.assertNotIn(run_b, runs_a)
        contracts_a = self.Contract.with_user(user_a).with_context(
            allowed_company_ids=[self.env.company.id]).search([])
        self.assertNotIn(
            run_b.payslip_ids[0].contract_id, contracts_a)

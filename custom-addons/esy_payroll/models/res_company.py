# -*- coding: utf-8 -*-
from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    esy_payroll_journal_id = fields.Many2one(
        'account.journal', string='Payroll Journal',
        domain="[('type', '=', 'general')]",
        help='Default journal used for the payroll accrual entry.')
    esy_payroll_expense_account_id = fields.Many2one(
        'account.account', string='Salary Expense Account',
        help='Account debited with the gross salaries on payroll '
             'confirmation.')
    esy_payroll_payable_account_id = fields.Many2one(
        'account.account', string='Salaries Payable Account',
        help='Account credited with the net amount owed to employees.')
    esy_payroll_deduction_account_id = fields.Many2one(
        'account.account', string='Payroll Deductions Account',
        help='Account credited with the total deductions withheld from '
             'employees (taxes, insurance, loans...). Falls back to the '
             'salaries payable account when empty.')

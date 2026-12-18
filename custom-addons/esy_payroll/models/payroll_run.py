# -*- coding: utf-8 -*-
import calendar
from datetime import date

from odoo import api, fields, models, _
from odoo.exceptions import UserError

MONTH_SELECTION = [
    ('01', 'January'), ('02', 'February'), ('03', 'March'),
    ('04', 'April'), ('05', 'May'), ('06', 'June'), ('07', 'July'),
    ('08', 'August'), ('09', 'September'), ('10', 'October'),
    ('11', 'November'), ('12', 'December'),
]


class EsyPayrollRun(models.Model):
    _name = 'esy.payroll.run'
    _description = 'Payroll Run'
    _order = 'year desc, month desc, id desc'

    name = fields.Char(
        string='Name', compute='_compute_name', store=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        related='company_id.currency_id', store=True, readonly=True)
    year = fields.Integer(
        string='Year', required=True,
        default=lambda self: date.today().year)
    month = fields.Selection(
        MONTH_SELECTION, string='Month', required=True,
        default=lambda self: '%02d' % date.today().month)
    date_from = fields.Date(
        string='From', compute='_compute_dates', store=True)
    date_to = fields.Date(
        string='To', compute='_compute_dates', store=True)
    state = fields.Selection(
        [('draft', 'Draft'), ('confirmed', 'Confirmed'),
         ('paid', 'Paid'), ('cancelled', 'Cancelled')],
        string='Status', required=True, default='draft')
    payslip_ids = fields.One2many(
        'esy.payroll.payslip', 'run_id', string='Payslips')
    payslip_count = fields.Integer(
        string='Payslip Count', compute='_compute_totals', store=True)
    total_gross = fields.Monetary(
        string='Total Gross', compute='_compute_totals', store=True)
    total_deduction = fields.Monetary(
        string='Total Deductions', compute='_compute_totals', store=True)
    total_net = fields.Monetary(
        string='Total Net', compute='_compute_totals', store=True)
    journal_id = fields.Many2one(
        'account.journal', string='Journal',
        domain="[('type', '=', 'general')]",
        default=lambda self: self._default_journal())
    expense_account_id = fields.Many2one(
        'account.account', string='Salary Expense Account',
        default=lambda self: self._default_expense_account())
    payable_account_id = fields.Many2one(
        'account.account', string='Salaries Payable Account',
        default=lambda self: self._default_payable_account())
    deduction_account_id = fields.Many2one(
        'account.account', string='Deductions Account',
        help='Credited with the total deductions. Falls back to the '
             'salaries payable account when empty.',
        default=lambda self: self._default_deduction_account())
    move_id = fields.Many2one(
        'account.move', string='Journal Entry', readonly=True,
        copy=False)
    payment_journal_id = fields.Many2one(
        'account.journal', string='Payment Journal',
        domain="[('type', 'in', ('bank', 'cash'))]",
        help='Optional reference: the bank/cash journal the salaries '
             'were paid from. Recording the payment itself stays in '
             'Accounting.')
    paid_date = fields.Date(string='Payment Date', copy=False)
    note = fields.Text(string='Notes')

    _period_company_unique = models.Constraint(
        'unique(company_id, year, month)',
        'A payroll run already exists for this company and period.')

    # ------------------------------------------------------------------
    # Defaults: company configuration first, then a chart search.
    # ------------------------------------------------------------------
    def _default_journal(self):
        company = self.env.company
        if company.esy_payroll_journal_id:
            return company.esy_payroll_journal_id
        return self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', company.id)], limit=1)

    def _search_account(self, types, keywords):
        company = self.env.company
        domain = [
            ('account_type', 'in', types),
            ('company_ids', 'in', company.id)]
        for keyword in keywords:
            account = self.env['account.account'].search(
                domain + [('name', 'ilike', keyword)],
                order='code', limit=1)
            if account:
                return account
        return self.env['account.account'].search(
            domain, order='code', limit=1)

    def _default_expense_account(self):
        company = self.env.company
        if company.esy_payroll_expense_account_id:
            return company.esy_payroll_expense_account_id
        return self._search_account(
            ['expense'], ['salary', 'salaries', 'wage', 'رواتب', 'أجور'])

    def _default_payable_account(self):
        company = self.env.company
        if company.esy_payroll_payable_account_id:
            return company.esy_payroll_payable_account_id
        return self._search_account(
            ['liability_payable', 'liability_current'],
            ['payroll', 'salary', 'salaries', 'رواتب'])

    def _default_deduction_account(self):
        company = self.env.company
        if company.esy_payroll_deduction_account_id:
            return company.esy_payroll_deduction_account_id
        return self.env['account.account']

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('year', 'month')
    def _compute_name(self):
        for run in self:
            run.name = _('Payroll %(month)s/%(year)s') % {
                'month': run.month or '',
                'year': run.year or ''}

    @api.depends('year', 'month')
    def _compute_dates(self):
        for run in self:
            if run.year and run.month:
                month = int(run.month)
                last = calendar.monthrange(run.year, month)[1]
                run.date_from = date(run.year, month, 1)
                run.date_to = date(run.year, month, last)
            else:
                run.date_from = False
                run.date_to = False

    @api.depends('payslip_ids.gross_amount',
                 'payslip_ids.deduction_amount',
                 'payslip_ids.net_amount')
    def _compute_totals(self):
        for run in self:
            run.payslip_count = len(run.payslip_ids)
            run.total_gross = sum(run.payslip_ids.mapped('gross_amount'))
            run.total_deduction = sum(
                run.payslip_ids.mapped('deduction_amount'))
            run.total_net = sum(run.payslip_ids.mapped('net_amount'))

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_generate_payslips(self):
        Payslip = self.env['esy.payroll.payslip']
        Contract = self.env['esy.payroll.contract']
        for run in self:
            if run.state != 'draft':
                raise UserError(_(
                    'Payslips can only be generated on a draft run.'))
            run.payslip_ids.unlink()
            contracts = Contract.search([
                ('company_id', '=', run.company_id.id),
                ('active', '=', True)])
            for contract in contracts:
                if not contract._covers_period(run.date_from, run.date_to):
                    continue
                Payslip.create({
                    'run_id': run.id,
                    'employee_id': contract.employee_id.id,
                    'contract_id': contract.id,
                    'line_ids': [
                        (0, 0, vals)
                        for vals in contract.get_payslip_line_vals()],
                })
        return True

    def _prepare_move_lines(self):
        self.ensure_one()
        lines = [(0, 0, {
            'name': _('Salaries — %(name)s', name=self.name),
            'account_id': self.expense_account_id.id,
            'debit': self.total_gross,
            'credit': 0.0,
        }), (0, 0, {
            'name': _('Net salaries payable — %(name)s', name=self.name),
            'account_id': self.payable_account_id.id,
            'debit': 0.0,
            'credit': self.total_net,
        })]
        if self.total_deduction:
            lines.append((0, 0, {
                'name': _('Payroll deductions — %(name)s',
                            name=self.name),
                'account_id': (self.deduction_account_id
                               or self.payable_account_id).id,
                'debit': 0.0,
                'credit': self.total_deduction,
            }))
        return lines

    def action_confirm(self):
        for run in self:
            if run.state != 'draft':
                raise UserError(_(
                    'Only a draft run can be confirmed.'))
            if not run.payslip_ids:
                raise UserError(_(
                    'Generate the payslips before confirming the run.'))
            if run.total_gross:
                missing = []
                if not run.journal_id:
                    missing.append(_('journal'))
                if not run.expense_account_id:
                    missing.append(_('salary expense account'))
                if not run.payable_account_id:
                    missing.append(_('salaries payable account'))
                if missing:
                    raise UserError(_(
                        'Set the %(fields)s on the run (or in the '
                        'company payroll settings) before confirming.',
                        fields=', '.join(missing)))
                move = self.env['account.move'].create({
                    'move_type': 'entry',
                    'journal_id': run.journal_id.id,
                    'date': run.date_to,
                    'ref': run.name,
                    'company_id': run.company_id.id,
                    'line_ids': run._prepare_move_lines(),
                })
                move.action_post()
                run.move_id = move
            run.state = 'confirmed'
        return True

    def action_mark_paid(self):
        for run in self:
            if run.state != 'confirmed':
                raise UserError(_(
                    'Only a confirmed run can be marked as paid.'))
            run.state = 'paid'
            if not run.paid_date:
                run.paid_date = date.today()
        return True

    def action_cancel(self):
        for run in self:
            if run.state == 'paid':
                raise UserError(_(
                    'A paid run cannot be cancelled.'))
            if run.state not in ('draft', 'confirmed'):
                raise UserError(_('This run cannot be cancelled.'))
            if run.move_id:
                move = run.move_id
                run.move_id = False
                if move.state == 'posted':
                    move.button_cancel()
                move.unlink()
            run.state = 'cancelled'
        return True

    def action_back_to_draft(self):
        for run in self:
            if run.state != 'cancelled':
                raise UserError(_(
                    'Only a cancelled run can go back to draft.'))
            run.state = 'draft'
        return True

# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EsyPayrollPayslip(models.Model):
    _name = 'esy.payroll.payslip'
    _description = 'Payslip'
    _order = 'run_id desc, employee_id'

    name = fields.Char(
        string='Name', compute='_compute_name', store=True)
    run_id = fields.Many2one(
        'esy.payroll.run', string='Payroll Run', required=True,
        ondelete='cascade', index=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True,
        ondelete='restrict', index=True)
    contract_id = fields.Many2one(
        'esy.payroll.contract', string='Contract', ondelete='set null')
    company_id = fields.Many2one(
        'res.company', string='Company',
        related='run_id.company_id', store=True, readonly=True,
        index=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        related='run_id.currency_id', store=True, readonly=True)
    state = fields.Selection(
        string='Status', related='run_id.state', store=True,
        readonly=True)
    line_ids = fields.One2many(
        'esy.payroll.payslip.line', 'payslip_id', string='Payslip Lines')
    gross_amount = fields.Monetary(
        string='Gross', compute='_compute_amounts', store=True)
    deduction_amount = fields.Monetary(
        string='Deductions', compute='_compute_amounts', store=True)
    net_amount = fields.Monetary(
        string='Net', compute='_compute_amounts', store=True)
    note = fields.Text(string='Notes')

    @api.depends('employee_id', 'run_id.name')
    def _compute_name(self):
        for payslip in self:
            payslip.name = '%s — %s' % (
                payslip.employee_id.name or '',
                payslip.run_id.name or '')

    @api.depends('line_ids.amount', 'line_ids.kind')
    def _compute_amounts(self):
        for payslip in self:
            gross = sum(
                line.amount for line in payslip.line_ids
                if line.kind == 'earning')
            deductions = sum(
                line.amount for line in payslip.line_ids
                if line.kind == 'deduction')
            payslip.gross_amount = gross
            payslip.deduction_amount = deductions
            payslip.net_amount = gross - deductions

    def _check_run_editable(self):
        for payslip in self:
            if payslip.run_id.state != 'draft':
                raise UserError(_(
                    'Payslips of a %(state)s run cannot be modified. '
                    'Only draft runs are editable.',
                    state=payslip.run_id.state))

    def write(self, vals):
        # State itself follows the run through the related field; every
        # other change is locked once the run leaves draft.
        if any(key != 'state' for key in vals):
            self._check_run_editable()
        return super().write(vals)

    def unlink(self):
        self._check_run_editable()
        return super().unlink()

    def action_print_payslip(self):
        return self.env.ref(
            'esy_payroll.action_report_payslip').report_action(self)


class EsyPayrollPayslipLine(models.Model):
    _name = 'esy.payroll.payslip.line'
    _description = 'Payslip Line'
    _order = 'sequence, id'

    payslip_id = fields.Many2one(
        'esy.payroll.payslip', string='Payslip', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', string='Company',
        related='payslip_id.company_id', store=True, readonly=True,
        index=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        related='payslip_id.currency_id', store=True, readonly=True)
    name = fields.Char(string='Name', required=True)
    kind = fields.Selection(
        [('earning', 'Earning'), ('deduction', 'Deduction')],
        string='Type', required=True, default='earning')
    origin = fields.Selection(
        [('wage', 'Basic Wage'), ('allowance', 'Contract Allowance'),
         ('deduction', 'Contract Deduction'), ('manual', 'Manual')],
        string='Origin', default='manual')
    amount = fields.Monetary(string='Amount', default=0.0)
    contract_line_id = fields.Many2one(
        'esy.payroll.contract.line', string='Contract Line',
        ondelete='set null')
    sequence = fields.Integer(string='Sequence', default=10)

    def _check_editable(self):
        for line in self:
            if line.payslip_id.run_id.state != 'draft':
                raise UserError(_(
                    'Payslip lines cannot be modified once the run '
                    'is %(state)s.', state=line.payslip_id.run_id.state))

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._check_editable()
        return lines

    def write(self, vals):
        self._check_editable()
        return super().write(vals)

    def unlink(self):
        self._check_editable()
        return super().unlink()

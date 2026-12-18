# -*- coding: utf-8 -*-
from odoo import api, fields, models, _


class EsyPayrollContract(models.Model):
    _name = 'esy.payroll.contract'
    _description = 'Payroll Contract'
    _order = 'employee_id'

    name = fields.Char(
        string='Name', compute='_compute_name', store=True)
    employee_id = fields.Many2one(
        'hr.employee', string='Employee', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        related='company_id.currency_id', store=True, readonly=True)
    monthly_wage = fields.Monetary(
        string='Monthly Wage', required=True, default=0.0,
        help='Fixed monthly basic wage for this employee.')
    date_start = fields.Date(
        string='Start Date',
        help='The contract generates payslips for periods ending on or '
             'after this date. Empty means no start limit.')
    date_end = fields.Date(
        string='End Date',
        help='The contract generates payslips for periods starting on '
             'or before this date. Empty means no end limit.')
    active = fields.Boolean(string='Active', default=True)
    allowance_line_ids = fields.One2many(
        'esy.payroll.contract.line', 'contract_id',
        string='Recurring Allowances',
        domain=[('kind', '=', 'earning')],
        context={'default_kind': 'earning'})
    deduction_line_ids = fields.One2many(
        'esy.payroll.contract.line', 'contract_id',
        string='Recurring Deductions',
        domain=[('kind', '=', 'deduction')],
        context={'default_kind': 'deduction'})
    note = fields.Text(string='Notes')

    _employee_company_unique = models.Constraint(
        'unique(employee_id, company_id)',
        'An employee can have only one payroll contract per company.')

    @api.depends('employee_id', 'monthly_wage')
    def _compute_name(self):
        for contract in self:
            if contract.employee_id:
                contract.name = '%s — %s' % (
                    contract.employee_id.name,
                    contract.monthly_wage)
            else:
                contract.name = ''

    def _covers_period(self, date_from, date_to):
        """True when this contract is active for the given period."""
        self.ensure_one()
        if not self.active:
            return False
        if self.date_start and self.date_start > date_to:
            return False
        if self.date_end and self.date_end < date_from:
            return False
        return True

    def get_payslip_line_vals(self):
        """Return the payslip line values for one monthly run.

        Computation is deterministic and documented for the officer:
        1. fixed earning lines are summed;
        2. percentage earning lines on the wage are computed;
        3. percentage earning lines on the gross are computed against
           (wage + fixed earnings + wage-based percentage earnings);
        4. gross = wage + all earning lines;
        5. percentage deduction lines use the wage or the gross from
           step 4 as their base.
        """
        self.ensure_one()
        wage = self.monthly_wage
        earnings = self.allowance_line_ids.sorted('sequence')
        deductions = self.deduction_line_ids.sorted('sequence')

        fixed_earnings = sum(
            line.amount for line in earnings if line.calc_type == 'fixed')
        pct_wage_earnings = sum(
            line.amount_for(wage) for line in earnings
            if line.calc_type == 'percent' and line.percent_base == 'wage')
        gross_base = wage + fixed_earnings + pct_wage_earnings
        pct_gross_earnings = sum(
            line.amount_for(gross_base) for line in earnings
            if line.calc_type == 'percent' and line.percent_base == 'gross')
        gross = gross_base + pct_gross_earnings

        vals = [{
            'name': _('Basic Wage'),
            'kind': 'earning',
            'origin': 'wage',
            'amount': wage,
            'sequence': 1,
        }]
        for line in earnings:
            if line.calc_type == 'fixed':
                amount = line.amount
            elif line.percent_base == 'wage':
                amount = line.amount_for(wage)
            else:
                amount = line.amount_for(gross_base)
            vals.append({
                'name': line.name,
                'kind': 'earning',
                'origin': 'allowance',
                'amount': amount,
                'sequence': 10 + line.sequence,
                'contract_line_id': line.id,
            })
        for line in deductions:
            if line.calc_type == 'fixed':
                amount = line.amount
            else:
                base = wage if line.percent_base == 'wage' else gross
                amount = line.amount_for(base)
            vals.append({
                'name': line.name,
                'kind': 'deduction',
                'origin': 'deduction',
                'amount': amount,
                'sequence': 10 + line.sequence,
                'contract_line_id': line.id,
            })
        return vals


class EsyPayrollContractLine(models.Model):
    _name = 'esy.payroll.contract.line'
    _description = 'Payroll Contract Line'
    _order = 'sequence, id'

    contract_id = fields.Many2one(
        'esy.payroll.contract', string='Contract', required=True,
        ondelete='cascade', index=True)
    company_id = fields.Many2one(
        'res.company', string='Company',
        related='contract_id.company_id', store=True, readonly=True,
        index=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        related='contract_id.currency_id', store=True, readonly=True)
    name = fields.Char(string='Name', required=True)
    kind = fields.Selection(
        [('earning', 'Earning'), ('deduction', 'Deduction')],
        string='Type', required=True, default='earning')
    calc_type = fields.Selection(
        [('fixed', 'Fixed Amount'), ('percent', 'Percentage')],
        string='Calculation', required=True, default='fixed',
        help='Fixed amount, or a percentage of the wage / gross. '
             'Percentages are fully configurable: no statutory rate is '
             'built into the system.')
    amount = fields.Monetary(
        string='Amount', default=0.0,
        help='Used when the calculation is a fixed amount.')
    rate = fields.Float(
        string='Rate (%)', default=0.0,
        help='Percentage used when the calculation is a percentage. '
             'Set the rate your company applies (tax, insurance...); '
             'the default is zero.')
    percent_base = fields.Selection(
        [('wage', 'Monthly Wage'), ('gross', 'Gross Earnings')],
        string='Percentage Base', default='wage',
        help='What the percentage applies to: the monthly wage, or the '
             'gross earnings of the payslip.')
    sequence = fields.Integer(string='Sequence', default=10)

    def amount_for(self, base):
        """Amount of a percentage line against the given base."""
        self.ensure_one()
        return base * (self.rate or 0.0) / 100.0

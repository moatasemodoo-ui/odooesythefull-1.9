# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
import base64
import io

import xlsxwriter

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class FlousflowBudget(models.Model):
    _name = 'flousflow.account.budget'
    _description = 'FlousFlow Budget'
    _inherit = ['mail.thread']
    _order = 'date_from desc, id desc'
    _check_company_auto = True

    name = fields.Char(string='Budget Name', required=True, tracking=True)
    user_id = fields.Many2one(
        'res.users', string='Responsible', default=lambda self: self.env.user)
    date_from = fields.Date(string='Start Date', required=True, tracking=True)
    date_to = fields.Date(string='End Date', required=True, tracking=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    state = fields.Selection(
        [('draft', 'Draft'), ('confirm', 'Confirmed'), ('validate', 'Validated'),
         ('done', 'Done'), ('cancel', 'Cancelled')],
        string='Status', default='draft', required=True, copy=False,
        tracking=True, readonly=True)
    line_ids = fields.One2many(
        'flousflow.account.budget.line', 'budget_id', string='Budget Lines', copy=True)

    def action_confirm(self):
        return self._transition('draft', 'confirm')

    def action_validate(self):
        return self._transition('confirm', 'validate')

    def action_done(self):
        return self._transition('validate', 'done')

    def action_cancel(self):
        invalid = self.filtered(lambda budget: budget.state in ('done', 'cancel'))
        if invalid:
            raise UserError(_('Done or cancelled budgets cannot be cancelled.'))
        self.write({'state': 'cancel'})
        return True

    def action_draft(self):
        return self._transition(('confirm', 'cancel'), 'draft')

    # ------------------------------------------------------------------
    # Budget vs Actual report (Phase 3A): one row builder feeding the
    # on-screen lines, the QWeb PDF and the XLSX export, so all three
    # always agree.
    # ------------------------------------------------------------------
    def _get_report_rows(self):
        self.ensure_one()
        rows = []
        for line in self.line_ids:
            planned = line.planned_amount
            actual = line.practical_amount
            rows.append({
                'label': line.name,
                'accounts': ', '.join(
                    line.account_ids.mapped('display_name')),
                'analytic': ', '.join(
                    line.analytic_account_ids.mapped('display_name')),
                'date_from': line.date_from,
                'date_to': line.date_to,
                'planned': planned,
                'actual': actual,
                'theoretical': line.theoretical_amount,
                'variance': actual - planned,
                'variance_percent': (
                    (actual - planned) / abs(planned) * 100.0
                    if planned else 0.0),
                'achievement': line.percentage,
            })
        return rows

    def _get_report_totals(self, rows=None):
        self.ensure_one()
        rows = self._get_report_rows() if rows is None else rows
        return {
            'planned': sum(row['planned'] for row in rows),
            'actual': sum(row['actual'] for row in rows),
            'theoretical': sum(row['theoretical'] for row in rows),
            'variance': sum(row['variance'] for row in rows),
        }

    def action_print_budget_report(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError(_('Add budget lines before printing the report.'))
        return self.env.ref(
            'flousflow_accounting.action_report_budget_vs_actual'
        ).report_action(self)

    def action_export_budget_xlsx(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError(_('Add budget lines before exporting the report.'))
        rows = self._get_report_rows()
        totals = self._get_report_totals(rows)
        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {'in_memory': True})
        worksheet = workbook.add_worksheet(_('Budget vs Actual')[:31])
        title_format = workbook.add_format({'bold': True, 'font_size': 14})
        header_format = workbook.add_format({
            'bold': True, 'bg_color': '#714060', 'font_color': '#FFFFFF'})
        money_format = workbook.add_format(
            {'num_format': '#,##0.00;[Red]-#,##0.00'})
        percent_format = workbook.add_format({'num_format': '0.00"%"'})
        total_format = workbook.add_format({
            'bold': True, 'num_format': '#,##0.00;[Red]-#,##0.00'})
        worksheet.write(0, 0, self.name, title_format)
        worksheet.write(1, 0, _('Company'))
        worksheet.write(1, 1, self.company_id.display_name)
        worksheet.write(2, 0, _('Period'))
        worksheet.write(2, 1, '%s - %s' % (self.date_from, self.date_to))
        headers = [
            _('Budget Line'), _('Accounts'), _('Analytic Accounts'),
            _('From'), _('To'), _('Planned'), _('Actual'), _('Theoretical'),
            _('Variance'), _('Variance %'), _('Achievement %')]
        for column, header in enumerate(headers):
            worksheet.write(4, column, header, header_format)
        for row_index, row in enumerate(rows, start=5):
            worksheet.write(row_index, 0, row['label'])
            worksheet.write(row_index, 1, row['accounts'])
            worksheet.write(row_index, 2, row['analytic'])
            worksheet.write(row_index, 3, str(row['date_from']))
            worksheet.write(row_index, 4, str(row['date_to']))
            for column, amount in enumerate(
                    (row['planned'], row['actual'], row['theoretical'],
                     row['variance']), start=5):
                worksheet.write_number(row_index, column, amount, money_format)
            worksheet.write_number(
                row_index, 9, row['variance_percent'], percent_format)
            worksheet.write_number(
                row_index, 10, row['achievement'], percent_format)
        total_row = 5 + len(rows)
        worksheet.write(total_row, 0, _('Total'), total_format)
        for column, amount in enumerate(
                (totals['planned'], totals['actual'], totals['theoretical'],
                 totals['variance']), start=5):
            worksheet.write_number(total_row, column, amount, total_format)
        worksheet.set_column(0, 2, 30)
        worksheet.set_column(3, 4, 12)
        worksheet.set_column(5, 10, 16)
        workbook.close()
        attachment = self.env['ir.attachment'].create({
            'name': 'budget_vs_actual_%s.xlsx' % self.id,
            'type': 'binary',
            'datas': base64.b64encode(output.getvalue()),
            'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'res_model': self._name,
            'res_id': self.id,
        })
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % attachment.id,
            'target': 'self',
        }

    def _transition(self, source_states, target_state):
        allowed = {source_states} if isinstance(source_states, str) else set(source_states)
        if any(budget.state not in allowed for budget in self):
            raise UserError(_(
                'This budget transition is not allowed from the current status.'))
        self.write({'state': target_state})
        return True

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for budget in self:
            if budget.date_from > budget.date_to:
                raise ValidationError(_('Start date must be before end date.'))
            if any(
                    line.date_from < budget.date_from
                    or line.date_to > budget.date_to
                    for line in budget.line_ids):
                raise ValidationError(_(
                    'Budget line dates must stay within the budget period.'))


class FlousflowBudgetLine(models.Model):
    _name = 'flousflow.account.budget.line'
    _description = 'FlousFlow Budget Line'
    _order = 'date_from, id'

    budget_id = fields.Many2one(
        'flousflow.account.budget', string='Budget',
        ondelete='cascade', required=True, index=True)
    name = fields.Char(compute='_compute_name', string='Label')
    account_ids = fields.Many2many(
        'account.account', 'flousflow_budget_account_rel',
        'line_id', 'account_id', string='Accounts', check_company=True)
    analytic_account_ids = fields.Many2many(
        'account.analytic.account', 'flousflow_budget_analytic_account_rel',
        'line_id', 'analytic_account_id', string='Analytic Accounts',
        check_company=True)
    date_from = fields.Date(string='Start Date', required=True)
    date_to = fields.Date(string='End Date', required=True)
    company_id = fields.Many2one(
        related='budget_id.company_id', string='Company',
        store=True, readonly=True)
    currency_id = fields.Many2one(related='company_id.currency_id')

    planned_amount = fields.Monetary(
        string='Planned Amount', required=True,
        help="Positive amount for revenue, negative amount for cost.")
    practical_amount = fields.Monetary(
        compute='_compute_practical_amount', string='Actual Amount',
        help="Amount really earned or spent.")
    theoretical_amount = fields.Monetary(
        compute='_compute_theoretical_amount', string='Theoretical Amount',
        help="Amount expected at this date (prorated by time).")
    percentage = fields.Float(
        compute='_compute_percentage', string='Achievement (%)',
        help="Actual vs theoretical. Above 100% means over budget for revenue.")
    is_above_budget = fields.Boolean(compute='_compute_above_budget', string='Above Budget')
    state = fields.Selection(related='budget_id.state', string='Budget State', readonly=True)

    @api.depends('budget_id.name', 'account_ids')
    def _compute_name(self):
        for line in self:
            name = line.budget_id.name or ''
            if line.account_ids:
                name = '%s (%s)' % (name, ', '.join(line.account_ids.mapped('code') or []))
            line.name = name

    @api.depends('account_ids', 'analytic_account_ids', 'date_from', 'date_to')
    def _compute_practical_amount(self):
        for line in self:
            line.practical_amount = 0.0
            if not line.account_ids or not line.date_from or not line.date_to:
                continue
            if line.analytic_account_ids:
                analytic_domain = [
                    ('company_id', '=', line.company_id.id),
                    ('date', '>=', line.date_from),
                    ('date', '<=', line.date_to),
                    ('auto_account_id', 'in', line.analytic_account_ids.ids),
                    ('general_account_id', 'in', line.account_ids.ids),
                ]
                groups = self.env['account.analytic.line']._read_group(
                    analytic_domain, aggregates=['amount:sum'])
                line.practical_amount = (groups[0][0] if groups else 0.0) or 0.0
                continue
            domain = [
                ('account_id', 'in', line.account_ids.ids),
                ('company_id', '=', line.company_id.id),
                ('parent_state', '=', 'posted'),
                ('date', '>=', line.date_from),
                ('date', '<=', line.date_to),
            ]
            groups = self.env['account.move.line']._read_group(
                domain, aggregates=['debit:sum', 'credit:sum'])
            if groups:
                debit, credit = groups[0]
                line.practical_amount = (credit or 0.0) - (debit or 0.0)

    @api.depends('planned_amount', 'date_from', 'date_to')
    def _compute_theoretical_amount(self):
        today = fields.Date.today()
        for line in self:
            if not line.date_from or not line.date_to:
                line.theoretical_amount = line.planned_amount
                continue
            total = (line.date_to - line.date_from).days
            elapsed = (today - line.date_from).days
            if elapsed <= 0:
                line.theoretical_amount = 0.0
            elif total > 0 and today < line.date_to:
                line.theoretical_amount = (elapsed / total) * line.planned_amount
            else:
                line.theoretical_amount = line.planned_amount

    @api.depends('practical_amount', 'theoretical_amount')
    def _compute_percentage(self):
        for line in self:
            if line.theoretical_amount:
                line.percentage = (line.practical_amount / line.theoretical_amount) * 100.0
            else:
                line.percentage = 0.0

    @api.depends('practical_amount', 'theoretical_amount')
    def _compute_above_budget(self):
        for line in self:
            line.is_above_budget = bool(
                line.theoretical_amount
                and (line.practical_amount / line.theoretical_amount) > 1.0)

    @api.constrains('date_from', 'date_to', 'budget_id')
    def _check_line_dates(self):
        for line in self:
            if line.date_from > line.date_to:
                raise ValidationError(_('Line start date must be before end date.'))
            if (line.date_from < line.budget_id.date_from
                    or line.date_to > line.budget_id.date_to):
                raise ValidationError(
                    _('Budget line dates must stay within the budget period.'))

    def action_open_entries(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'account.action_account_moves_all_a')
        action['domain'] = [
            ('account_id', 'in', self.account_ids.ids),
            ('company_id', '=', self.company_id.id),
            ('date', '>=', self.date_from),
            ('date', '<=', self.date_to),
        ]
        return action

# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
from datetime import timedelta

from odoo import api, fields, models


class FlousflowDashboard(models.TransientModel):
    _name = 'flousflow.account.dashboard'
    _description = 'FlousFlow Accounting Dashboard'

    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(related='company_id.currency_id')

    total_bank = fields.Monetary(string='Bank & Cash', currency_field='currency_id')
    total_receivable = fields.Monetary(string='Receivable', currency_field='currency_id')
    total_payable = fields.Monetary(string='Payable', currency_field='currency_id')
    total_income = fields.Monetary(string='Income (YTD)', currency_field='currency_id')
    total_expense = fields.Monetary(string='Expenses (YTD)', currency_field='currency_id')
    net_profit = fields.Monetary(string='Net Profit (YTD)', currency_field='currency_id')

    open_invoices_count = fields.Integer(string='Open Invoices')
    open_bills_count = fields.Integer(string='Open Bills')
    overdue_invoices_count = fields.Integer(string='Overdue Invoices')

    journal_card_ids = fields.One2many(
        'flousflow.account.dashboard.journal', 'dashboard_id',
        string='Bank & Cash Journals')
    journals_title = fields.Char(string='Journals Title')

    @api.model
    def action_open(self):
        """Open the dashboard on a REAL record.

        The journal cards live in an embedded kanban whose object
        buttons need persisted line ids; a form opened on a virtual
        (NewId) record would call them with an empty recordset.  The
        menu therefore goes through a server action that creates the
        transient record first and then opens its form.
        """
        record = self.create({})
        action = self.env['ir.actions.act_window']._for_xml_id(
            'flousflow_accounting.flousflow_dashboard_action')
        action['res_id'] = record.id
        return action

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        company = self.env.company
        res.update(self._compute_metrics(company))
        res['company_id'] = company.id
        res['journals_title'] = self.env._('Bank & Cash Journals')
        res['journal_card_ids'] = [
            (0, 0, vals) for vals in self._journal_card_values(company)]
        return res

    # ------------------------------------------------------------------
    # Journal cards (bank & cash) with 30-day balance sparklines
    # ------------------------------------------------------------------
    def _journal_card_values(self, company):
        """One card per bank/cash journal of the company.

        Balance and activity come from the posted move lines of the
        journal's default account.  The sparkline is the end-of-day
        cumulative balance of the last 30 days, rendered server-side
        as an inline SVG (no JS libraries).
        """
        today = fields.Date.today()
        start = today - timedelta(days=29)
        journals = self.env['account.journal'].search([
            ('company_id', '=', company.id),
            ('type', 'in', ('bank', 'cash')),
            ('default_account_id', '!=', False),
        ], order='type, name')
        return [
            self._journal_card_value(journal, company, start, today)
            for journal in journals]

    def _journal_card_value(self, journal, company, start, today):
        aml = self.env['account.move.line']
        account = journal.default_account_id
        foreign = journal.currency_id and \
            journal.currency_id != company.currency_id
        amount_field = 'amount_currency' if foreign else 'balance'
        base = [('company_id', '=', company.id),
                ('parent_state', '=', 'posted'),
                ('account_id', '=', account.id)]

        def total(domain, aggregates):
            groups = aml._read_group(domain, aggregates=aggregates)
            if groups and groups[0]:
                return groups[0]
            return (0.0,) * len(aggregates)

        balance = total(base, ['%s:sum' % amount_field])[0] or 0.0

        window = base + [('date', '>=', start), ('date', '<=', today)]
        debit, credit = total(window, ['debit:sum', 'credit:sum'])
        activity = (debit or 0.0) + (credit or 0.0)

        opening = total(base + [('date', '<', start)],
                        ['%s:sum' % amount_field])[0] or 0.0
        daily = {}
        for day, day_sum in aml._read_group(
                window, groupby=['date:day'],
                aggregates=['%s:sum' % amount_field]):
            daily[day] = day_sum or 0.0
        series = []
        running = opening
        for offset in range(30):
            running += daily.get(start + timedelta(days=offset), 0.0)
            series.append(running)

        return {
            'journal_id': journal.id,
            'name': journal.display_name,
            'journal_type': journal.type,
            'is_bank': journal.type == 'bank',
            'currency_id': (journal.currency_id or company.currency_id).id,
            'balance': balance,
            'activity_30d': activity,
            'spark_svg': self._sparkline_svg(series),
            # Kanban template text nodes are not translated through the
            # view arch in Odoo 19, so every visible card label is
            # translated here, server-side, in the user's language.
            'balance_label': self.env._('Balance'),
            'activity_label': self.env._('Last 30 days activity'),
            'configure_label': self.env._(
                'Configure Bank' if journal.type == 'bank'
                else 'Configure Journal'),
            'transactions_label': self.env._('Transactions'),
        }

    @api.model
    def _smooth_path(self, xs, ys, width):
        """Catmull-Rom spline through the (xs, ys) anchors, expressed as
        cubic Bezier segments — the smooth professional curve language
        shared by every chart in the system."""
        points = list(zip(xs, ys))
        if len(points) == 1:
            return 'M0,%.1f L%d,%.1f' % (points[0][1], width, points[0][1])
        path = 'M%.1f,%.1f' % points[0]
        for i in range(len(points) - 1):
            p0 = points[i - 1] if i else points[0]
            p1 = points[i]
            p2 = points[i + 1]
            p3 = points[i + 2] if i + 2 < len(points) else p2
            c1x = p1[0] + (p2[0] - p0[0]) / 6.0
            c1y = p1[1] + (p2[1] - p0[1]) / 6.0
            c2x = p2[0] - (p3[0] - p1[0]) / 6.0
            c2y = p2[1] - (p3[1] - p1[1]) / 6.0
            path += ' C%.1f,%.1f %.1f,%.1f %.1f,%.1f' % (
                c1x, c1y, c2x, c2y, p2[0], p2[1])
        return path

    @api.model
    def _sparkline_svg(self, values, width=300, height=84):
        """Inline SVG area sparkline for a series of cumulative balances,
        drawn as a smooth Catmull-Rom curve. Colours are NOT baked in:
        the two paths carry ff-spark-area / ff-spark-line classes and
        the design-system layer paints them with the measured
        Enterprise "quiet chart" tokens (pale plot wash + thin light
        line, both modes). The presentation attributes below are only
        a fallback for contexts without the backend bundle (mail,
        exports)."""
        if not values:
            values = [0.0]
        low, high = min(values), max(values)
        pad = 6.0
        count = len(values)
        if count == 1:
            xs = [width / 2.0]
        else:
            xs = [i * width / (count - 1) for i in range(count)]
        if high - low < 1e-9:
            ys = [height / 2.0] * count
        else:
            span = high - low
            ys = [height - pad - (v - low) / span * (height - 2 * pad)
                  for v in values]
        line = self._smooth_path(xs, ys, width)
        area = '%s L%.1f,%d L0,%d Z' % (line, width, height, height)
        return (
            '<svg class="ff-spark" viewBox="0 0 %d %d" '
            'preserveAspectRatio="none" xmlns="http://www.w3.org/2000/svg" '
            'role="img" aria-hidden="true">'
            '<path class="ff-spark-area" d="%s" fill="#f9f7f8"/>'
            '<path class="ff-spark-line" d="%s" fill="none" stroke="#d8d2dc" '
            'stroke-width="1.6" stroke-linejoin="round" '
            'stroke-linecap="round" vector-effect="non-scaling-stroke"/>'
            '</svg>' % (width, height, area, line))

    def _read_group_sum(self, domain, aggregate):
        groups = self.env['account.move.line']._read_group(
            domain, aggregates=[aggregate])
        if groups and groups[0]:
            return groups[0][0] or 0.0
        return 0.0

    def _compute_metrics(self, company):
        aml = self.env['account.move.line']
        today = fields.Date.today()
        year_start = today.replace(month=1, day=1)
        base = [('company_id', '=', company.id), ('parent_state', '=', 'posted')]
        open_domain = base + [('full_reconcile_id', '=', False)]

        total_bank = self._read_group_sum(
            open_domain + [('account_id.account_type', '=', 'asset_cash')],
            'amount_residual:sum')
        total_receivable = self._read_group_sum(
            open_domain + [('account_id.account_type', '=', 'asset_receivable')],
            'amount_residual:sum')
        total_payable = -self._read_group_sum(
            open_domain + [('account_id.account_type', '=', 'liability_payable')],
            'amount_residual:sum')

        def period_balance(types):
            groups = aml._read_group(
                base + [
                    ('account_id.account_type', 'in', types),
                    ('date', '>=', year_start),
                    ('date', '<=', today),
                ],
                aggregates=['debit:sum', 'credit:sum'])
            if groups and groups[0]:
                debit, credit = groups[0]
                return (credit or 0.0) - (debit or 0.0)
            return 0.0

        total_income = period_balance(['income', 'income_other'])
        total_expense = -period_balance(
            ['expense', 'expense_depreciation', 'expense_direct_cost'])
        net_profit = total_income - total_expense

        move = self.env['account.move']
        open_invoices_count = move.search_count(
            [('company_id', '=', company.id),
             ('move_type', 'in', ('out_invoice', 'out_refund')),
             ('state', '=', 'posted'),
             ('payment_state', 'in', ('not_paid', 'partial'))])
        open_bills_count = move.search_count(
            [('company_id', '=', company.id),
             ('move_type', 'in', ('in_invoice', 'in_refund')),
             ('state', '=', 'posted'),
             ('payment_state', 'in', ('not_paid', 'partial'))])
        overdue_invoices_count = move.search_count(
            [('company_id', '=', company.id),
             ('move_type', 'in', ('out_invoice', 'out_refund')),
             ('state', '=', 'posted'),
             ('payment_state', 'in', ('not_paid', 'partial')),
             ('invoice_date_due', '<', today)])

        return {
            'total_bank': total_bank,
            'total_receivable': total_receivable,
            'total_payable': total_payable,
            'total_income': total_income,
            'total_expense': total_expense,
            'net_profit': net_profit,
            'open_invoices_count': open_invoices_count,
            'open_bills_count': open_bills_count,
            'overdue_invoices_count': overdue_invoices_count,
        }

    def action_refresh(self):
        self.ensure_one()
        vals = self._compute_metrics(self.company_id)
        vals['journals_title'] = self.env._('Bank & Cash Journals')
        vals['journal_card_ids'] = [(5, 0, 0)] + [
            (0, 0, card) for card in self._journal_card_values(self.company_id)]
        self.write(vals)
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'current',
        }


class FlousflowDashboardJournal(models.TransientModel):
    _name = 'flousflow.account.dashboard.journal'
    _description = 'FlousFlow Dashboard Journal Card'
    _order = 'journal_type, name'

    dashboard_id = fields.Many2one(
        'flousflow.account.dashboard', string='Dashboard',
        required=True, ondelete='cascade')
    journal_id = fields.Many2one(
        'account.journal', string='Journal', required=True)
    name = fields.Char(string='Journal')
    journal_type = fields.Selection(
        [('bank', 'Bank'), ('cash', 'Cash')], string='Type')
    is_bank = fields.Boolean(string='Is Bank')
    currency_id = fields.Many2one('res.currency', string='Currency')
    balance = fields.Monetary(string='Balance', currency_field='currency_id')
    activity_30d = fields.Monetary(
        string='Last 30 days activity', currency_field='currency_id')
    spark_svg = fields.Html(string='Balance Trend', sanitize=False)
    balance_label = fields.Char(string='Balance Label')
    activity_label = fields.Char(string='Activity Label')
    configure_label = fields.Char(string='Configure Label')
    transactions_label = fields.Char(string='Transactions Label')

    def action_configure(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'account.journal',
            'res_id': self.journal_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_transactions(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.name,
            'res_model': 'account.move.line',
            'view_mode': 'list,pivot,graph,form',
            'domain': [('journal_id', '=', self.journal_id.id),
                       ('parent_state', '=', 'posted')],
            'target': 'current',
        }

# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
"""Bank statement import + automatic matching (Phase 3A).

Imports a bank statement file (CSV or XLSX) into core
``account.bank.statement`` / ``account.bank.statement.line`` records for
one bank/cash journal, then optionally auto-reconciles the imported
lines whose match is unambiguous: a single candidate journal item with
the exact residual amount and a suggestion score at or above the
configured threshold (the scoring itself lives in
``flousflow.account.bank.reconcile.session`` and is reused as-is).
Anything less clear stays open for the manual reconciliation session.
No external bank feeds are involved.
"""
import base64
import csv
import io
from datetime import datetime

from odoo import api, fields, models, _
from odoo.exceptions import UserError

try:
    import openpyxl
except ImportError:  # pragma: no cover - openpyxl ships with Odoo
    openpyxl = None

_HEADER_ALIASES = {
    'date': ('date', 'value date', 'transaction date', 'booking date',
             'التاريخ', 'تاريخ'),
    'payment_ref': ('reference', 'ref', 'payment ref', 'payment reference',
                    'label', 'description', 'details', 'narrative',
                    'البيان', 'الوصف', 'المرجع'),
    'amount': ('amount', 'value', 'total', 'المبلغ'),
    'debit': ('debit', 'withdrawal', 'withdrawals', 'money out', 'مدين'),
    'credit': ('credit', 'deposit', 'deposits', 'money in', 'دائن'),
    'partner': ('partner', 'counterparty', 'payee', 'payer', 'الطرف',
                'الاسم'),
}
_DATE_FORMATS = (
    '%Y-%m-%d', '%Y/%m/%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y',
    '%d.%m.%Y', '%Y-%m-%d %H:%M:%S', '%d/%m/%y',
)


class FlousflowBankStatementImport(models.TransientModel):
    _name = 'flousflow.bank.statement.import'
    _description = 'Import Bank Statement'

    journal_id = fields.Many2one(
        'account.journal', string='Bank Journal', required=True,
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]",
        check_company=True)
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    file = fields.Binary(string='Statement File', required=True)
    filename = fields.Char(string='File Name')
    statement_name = fields.Char(
        string='Statement Name',
        help='Defaults to an automatic import reference.')
    auto_reconcile = fields.Boolean(
        string='Auto-Match Exact Lines', default=True,
        help='Immediately reconcile imported lines that have exactly one '
             'exact-amount candidate scoring at least the minimum score.')
    min_score = fields.Integer(
        string='Minimum Match Score', default=60,
        help='The suggestion engine scores partner (40), reference (30), '
             'exact amount (20) and close date (10). 60 means at least two '
             'strong signals must agree before anything is auto-matched.')
    statement_id = fields.Many2one(
        'account.bank.statement', string='Imported Statement', readonly=True)
    imported_count = fields.Integer(string='Imported Lines', readonly=True)
    matched_count = fields.Integer(string='Auto-Matched Lines', readonly=True)
    result_text = fields.Text(string='Import Result', readonly=True)

    @api.onchange('journal_id')
    def _onchange_journal_id(self):
        if self.journal_id:
            self.company_id = self.journal_id.company_id

    # ------------------------------------------------------------------
    # Parsing
    # ------------------------------------------------------------------
    def _map_header(self, header_row):
        """Map canonical field names to column indexes from a header row."""
        normalized = [
            str(cell or '').strip().lower() for cell in header_row]
        mapping = {}
        for field_name, aliases in _HEADER_ALIASES.items():
            for index, cell in enumerate(normalized):
                if cell in aliases:
                    mapping[field_name] = index
                    break
        return mapping

    def _parse_date(self, value):
        if value is None or value == '':
            return None
        if isinstance(value, datetime):
            return value.date()
        text = str(value).strip()
        for fmt in _DATE_FORMATS:
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return None

    def _parse_amount(self, value):
        if value is None or value == '':
            return None
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip().replace(',', '').replace('\u00a0', '')
        if text.startswith('(') and text.endswith(')'):
            text = '-' + text[1:-1]
        try:
            return float(text)
        except ValueError:
            return None

    def _rows_from_grid(self, grid):
        """Turn a raw cell grid (list of rows) into statement row dicts."""
        mapping = {}
        header_index = None
        for index, row in enumerate(grid[:10]):
            candidate = self._map_header(row)
            if 'date' in candidate and (
                    'amount' in candidate or 'debit' in candidate
                    or 'credit' in candidate):
                mapping = candidate
                header_index = index
                break
        if header_index is None:
            raise UserError(_(
                'Could not find a header row with Date and Amount columns. '
                'Supported headers include: Date, Reference/Description, '
                'Amount (or Debit/Credit), Partner.'))
        rows = []
        for raw in grid[header_index + 1:]:
            if not raw or all(
                    cell is None or str(cell).strip() == '' for cell in raw):
                continue

            def cell(field_name):
                index = mapping.get(field_name)
                if index is None or index >= len(raw):
                    return None
                return raw[index]

            date = self._parse_date(cell('date'))
            amount = self._parse_amount(cell('amount'))
            if amount is None:
                debit = self._parse_amount(cell('debit')) or 0.0
                credit = self._parse_amount(cell('credit')) or 0.0
                amount = credit - debit
            if date is None or amount is None:
                continue
            rows.append({
                'date': date,
                'payment_ref': str(cell('payment_ref') or '').strip(),
                'amount': amount,
                'partner_name': str(cell('partner') or '').strip(),
            })
        if not rows:
            raise UserError(_(
                'No usable statement rows were found in the file.'))
        return rows

    def _parse_file(self):
        self.ensure_one()
        if not self.file:
            raise UserError(_('Select a statement file first.'))
        raw = base64.b64decode(self.file)
        filename = (self.filename or '').lower()
        if filename.endswith('.xlsx') or raw[:2] == b'PK':
            if openpyxl is None:
                raise UserError(_(
                    'XLSX import requires the openpyxl library, which is '
                    'not available in this environment. Use CSV instead.'))
            workbook = openpyxl.load_workbook(
                io.BytesIO(raw), read_only=True, data_only=True)
            sheet = workbook.active
            grid = [list(row) for row in sheet.iter_rows(values_only=True)]
            workbook.close()
            return self._rows_from_grid(grid)
        text = raw.decode('utf-8-sig')
        sample = text[:4096]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
        except csv.Error:
            dialect = csv.excel
        reader = csv.reader(io.StringIO(text), dialect)
        return self._rows_from_grid([row for row in reader])

    # ------------------------------------------------------------------
    # Import + auto-match
    # ------------------------------------------------------------------
    def _find_partner(self, name):
        if not name:
            return False
        return self.env['res.partner'].search(
            [('name', '=', name)], limit=1)

    def _auto_match_line(self, bank_line):
        """Reconcile one imported line when its match is unambiguous:
        exactly one candidate, exact residual, score >= min_score."""
        session = self.env['flousflow.account.bank.reconcile.session'].create({
            'statement_line_id': bank_line.id,
            'company_id': bank_line.company_id.id,
        })
        session._refresh_candidates()
        currency = bank_line.currency_id
        exact = session.candidate_ids.filtered(
            lambda candidate: candidate.score >= self.min_score
            and currency.compare_amounts(
                abs(candidate.move_line_id.amount_residual),
                abs(bank_line.amount)) == 0)
        if len(exact) != 1:
            return False
        exact.selected = True
        session.action_reconcile()
        return True

    def action_import(self):
        self.ensure_one()
        rows = self._parse_file()
        journal = self.journal_id
        dates = [row['date'] for row in rows]
        statement = self.env['account.bank.statement'].create({
            'name': self.statement_name or _(
                'Imported Statement %s', fields.Date.today().isoformat()),
            'journal_id': journal.id,
            'company_id': journal.company_id.id,
            'date': min(dates),
        })
        lines = self.env['account.bank.statement.line']
        for row in rows:
            partner = self._find_partner(row['partner_name'])
            lines += self.env['account.bank.statement.line'].create({
                'statement_id': statement.id,
                'journal_id': journal.id,
                'date': row['date'],
                'payment_ref': row['payment_ref'] or _('Imported line'),
                'partner_id': partner.id if partner else False,
                'amount': row['amount'],
            })
        matched = 0
        if self.auto_reconcile:
            for line in lines:
                if not line.is_reconciled and self._auto_match_line(line):
                    matched += 1
        self.write({
            'statement_id': statement.id,
            'imported_count': len(lines),
            'matched_count': matched,
            'result_text': _(
                '%(imported)s statement line(s) imported into %(statement)s; '
                '%(matched)s line(s) auto-matched and reconciled; '
                '%(open)s line(s) left open for manual reconciliation.',
                imported=len(lines), statement=statement.display_name,
                matched=matched, open=len(lines) - matched),
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Imported Bank Statement'),
            'res_model': 'account.bank.statement',
            'res_id': statement.id,
            'view_mode': 'form',
            'target': 'current',
        }

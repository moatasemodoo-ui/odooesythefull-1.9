# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
"""Direct bank-reconciliation lines screen.

Core mechanism (proven in account/models/account_journal_dashboard.py):
the dashboard «Transactions» button calls ``open_action()``, which uses
``_select_action_to_open()`` and returns the statements-tree action for
bank/cash/credit journals.  We override ``open_action`` so those journals
open the statement-lines (reconciliation) screen directly, while the
statements list stays reachable from the card manage menu and from a
header button on the lines screen.

Core Community 19 ships no views for ``account.bank.statement.line`` and
no engine that applies ``account.reconcile.model`` records to a line, so
this file provides the line setup status, model application and the
partner/account setup wizard, reusing the existing FlousFlow manual
reconciliation wizard for matching open journal items.
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    def open_action(self):
        self.ensure_one()
        if self.type in ('bank', 'cash', 'credit') and not self.env.context.get('action_name'):
            action = self.env['ir.actions.act_window']._for_xml_id(
                'flousflow_accounting.flousflow_action_bank_statement_lines')
            action['context'] = {
                'default_journal_id': self.id,
                'search_default_journal_id': self.id,
                'search_default_unreconciled': 1,
            }
            action['domain'] = [('journal_id', '=', self.id)]
            return action
        return super().open_action()


class AccountBankStatementLine(models.Model):
    _inherit = 'account.bank.statement.line'

    flousflow_setup_status = fields.Selection(
        selection=[
            ('needs_partner', 'Set Partner'),
            ('needs_account', 'Set Account'),
            ('ready', 'Ready to Reconcile'),
            ('reconciled', 'Reconciled'),
        ],
        string='Setup Status',
        compute='_compute_flousflow_setup_status',
    )

    @api.depends('partner_id', 'is_reconciled', 'move_id.line_ids.account_id',
                 'journal_id.suspense_account_id')
    def _compute_flousflow_setup_status(self):
        for line in self:
            if line.is_reconciled:
                line.flousflow_setup_status = 'reconciled'
            elif not line.partner_id:
                line.flousflow_setup_status = 'needs_partner'
            elif line._flousflow_suspense_lines():
                line.flousflow_setup_status = 'needs_account'
            else:
                line.flousflow_setup_status = 'ready'

    def _flousflow_suspense_lines(self):
        self.ensure_one()
        _liquidity, suspense_lines, _other = self._seek_for_lines()
        return suspense_lines

    def _flousflow_write_counterpart(self, account, partner=None, label=None):
        """Replace the suspense counterpart with ``account`` (model application)."""
        self.ensure_one()
        if self.is_reconciled:
            raise UserError(_('This bank transaction is already reconciled.'))
        suspense_lines = self._flousflow_suspense_lines()
        if len(suspense_lines) != 1:
            raise UserError(_(
                'The bank transaction must contain exactly one suspense line '
                'before its account can be set.'))
        vals = {'account_id': account.id}
        if partner:
            vals['partner_id'] = partner.id
        elif self.partner_id:
            vals['partner_id'] = self.partner_id.id
        if label:
            vals['name'] = label
        suspense_lines.with_context(
            skip_account_move_synchronization=True).write(vals)
        self.checked = True
        return True

    def _flousflow_apply_reconcile_model(self, reconcile_model):
        self.ensure_one()
        model_lines = reconcile_model.line_ids
        if (len(model_lines) != 1 or model_lines.amount_type != 'percentage'
                or abs(model_lines.amount - 100.0) > 0.001):
            raise UserError(_(
                'Only single-account reconciliation models at 100%% can be '
                'applied here. Use the manual reconciliation for split models.'))
        return self._flousflow_write_counterpart(
            model_lines.account_id,
            partner=model_lines.partner_id or self.partner_id,
            label=model_lines.label or self.payment_ref or reconcile_model.name,
        )

    # ------------------------------------------------------------------
    # Actions used by the lines screen
    # ------------------------------------------------------------------
    def action_flousflow_open_setup(self):
        self.ensure_one()
        wizard = self.env['flousflow.statement.line.setup'].create({
            'statement_line_id': self.id,
            'partner_id': self.partner_id.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Set Partner / Account'),
            'res_model': 'flousflow.statement.line.setup',
            'res_id': wizard.id,
            'view_mode': 'form',
            'views': [[self.env.ref(
                'flousflow_accounting.view_flousflow_statement_line_setup_form').id, 'form']],
            'target': 'new',
        }

    def action_flousflow_upload_vendor_bill(self):
        self.ensure_one()
        if self.amount >= 0:
            raise UserError(_('A vendor bill can only be created from an outgoing bank transaction.'))
        if not self.partner_id:
            raise UserError(_('Set the partner first, then create the vendor bill.'))
        journal = self.env['account.journal'].search([
            ('type', '=', 'purchase'), ('company_id', '=', self.company_id.id)], limit=1)
        if not journal:
            raise UserError(_('No purchase journal is configured for this company.'))
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'journal_id': journal.id,
            'partner_id': self.partner_id.id,
            'invoice_date': self.date,
            'ref': self.payment_ref or self.name,
            'invoice_line_ids': [(0, 0, {
                'name': self.payment_ref or _('Bank transaction'),
                'quantity': 1.0,
                'price_unit': abs(self.amount),
            })],
        })
        if 'invoice_vendor_bill_id' in self._fields:
            self.invoice_vendor_bill_id = bill.id
        return {
            'type': 'ir.actions.act_window',
            'name': _('Vendor Bill'),
            'res_model': 'account.move',
            'res_id': bill.id,
            'view_mode': 'form',
            'views': [[False, 'form']],
            'target': 'current',
        }

    def action_flousflow_open_models(self):
        return self.env['ir.actions.act_window']._for_xml_id(
            'account.action_account_reconcile_model')

    def action_flousflow_open_statements(self):
        journal_id = (self.env.context.get('default_journal_id')
                      or self.env.context.get('search_default_journal_id')
                      or (self[:1].journal_id.id if self else False))
        journal = self.env['account.journal'].browse(journal_id) if journal_id else self.env['account.journal']
        action_name = {
            'bank': 'account.action_bank_statement_tree',
            'credit': 'account.action_credit_statement_tree',
            'cash': 'account.action_view_bank_statement_tree',
        }.get(journal.type, 'account.action_bank_statement_tree')
        action = self.env['ir.actions.act_window']._for_xml_id(action_name)
        if journal:
            action['domain'] = [('journal_id', '=', journal.id)]
            action['context'] = {'default_journal_id': journal.id,
                                 'search_default_journal_id': journal.id}
        return action


class FlousflowStatementLineSetup(models.TransientModel):
    _name = 'flousflow.statement.line.setup'
    _description = 'Bank Statement Line Setup'

    statement_line_id = fields.Many2one(
        'account.bank.statement.line', required=True, string='Bank Transaction')
    company_id = fields.Many2one(
        related='statement_line_id.company_id', readonly=True)
    partner_id = fields.Many2one('res.partner', string='Partner')
    account_id = fields.Many2one(
        'account.account', string='Account', check_company=True,
        domain="[('account_type', '!=', 'off_balance')]")
    reconcile_model_id = fields.Many2one(
        'account.reconcile.model', string='Reconciliation Model', check_company=True)

    def action_apply(self):
        self.ensure_one()
        line = self.statement_line_id
        if not (self.partner_id or self.account_id or self.reconcile_model_id):
            raise UserError(_('Choose a partner, an account or a reconciliation model.'))
        if self.partner_id:
            line.partner_id = self.partner_id
            suspense_lines = line._flousflow_suspense_lines()
            if suspense_lines:
                suspense_lines.with_context(
                    skip_account_move_synchronization=True).write(
                    {'partner_id': self.partner_id.id})
        if self.reconcile_model_id:
            line._flousflow_apply_reconcile_model(self.reconcile_model_id)
        elif self.account_id:
            line._flousflow_write_counterpart(
                self.account_id, partner=self.partner_id or line.partner_id,
                label=line.payment_ref)
        return {'type': 'ir.actions.act_window_close'}


class AccountReconcileModel(models.Model):
    _inherit = 'account.reconcile.model'

    @api.model
    def _flousflow_ensure_owner_current_account(self):
        """Create the Owner's Current Account + reconcile model per company."""
        Account = self.env['account.account']
        for company in self.env['res.company'].search([]):
            account = Account.with_company(company).search(
                [('code', '=', '303000')], limit=1)
            if not account:
                vals = {
                    'code': '303000',
                    'name': "Owner's Current Account",
                    'account_type': 'equity',
                }
                if 'company_id' in Account._fields:
                    vals['company_id'] = company.id
                account = Account.with_company(company).create(vals)
            model = self.search([
                ('name', '=', "Owner's Current Account"),
                ('company_id', '=', company.id)], limit=1)
            if not model:
                self.create({
                    'name': "Owner's Current Account",
                    'company_id': company.id,
                    'line_ids': [(0, 0, {
                        'account_id': account.id,
                        'amount_type': 'percentage',
                        'amount_string': '100',
                    })],
                })
        return True

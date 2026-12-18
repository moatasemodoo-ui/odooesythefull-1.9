# -*- coding: utf-8 -*-
# Part of FlousFlow Accounting
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

# Odoo 19 account.account account_type values, kept static so the rule
# form can offer a proper selection without depending on internals.
ACCOUNT_TYPES = [
    ('asset_receivable', 'Receivable'),
    ('asset_cash', 'Bank and Cash'),
    ('asset_current', 'Current Assets'),
    ('asset_non_current', 'Non-current Assets'),
    ('asset_prepayments', 'Prepayments'),
    ('asset_fixed', 'Fixed Assets'),
    ('liability_payable', 'Payable'),
    ('liability_credit_card', 'Credit Card'),
    ('liability_current', 'Current Liabilities'),
    ('liability_non_current', 'Non-current Liabilities'),
    ('equity', 'Equity'),
    ('equity_unaffected', 'Current Year Unallocated Earnings'),
    ('income', 'Revenue'),
    ('income_other', 'Other Income'),
    ('expense', 'Expenses'),
    ('expense_depreciation', 'Depreciation'),
    ('expense_direct_cost', 'Cost of Revenue'),
    ('expense_other', 'Other Expenses'),
    ('off_balance', 'Off-Balance Sheet'),
]


class FlousflowCashflowClassification(models.Model):
    """Cash-flow classification rule (Phase 3A).

    The Cash Flow Statement classifies every cash move by its counterpart
    lines. Companies can override the built-in logic (core cash-flow tags,
    then account types) with explicit rules: the first matching rule, in
    sequence order, decides the section. A rule matches when ANY
    counterpart line's account carries the rule's tag or has the rule's
    account type.
    """
    _name = 'flousflow.account.cashflow.classification'
    _description = 'Cash Flow Classification Rule'
    _order = 'sequence, id'
    _check_company_auto = True

    name = fields.Char(string='Rule Name', required=True)
    sequence = fields.Integer(string='Priority', default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        'res.company', string='Company',
        help='Leave empty to apply the rule to all companies.')
    section = fields.Selection(
        [('operating', 'Operating Activities'),
         ('investing', 'Investing Activities'),
         ('financing', 'Financing Activities')],
        string='Cash Flow Section', required=True, default='operating')
    account_tag_id = fields.Many2one(
        'account.account.tag', string='Account Tag',
        help='Match counterpart accounts carrying this tag.')
    account_type = fields.Selection(
        ACCOUNT_TYPES, string='Account Type',
        help='Match counterpart accounts of this type.')

    @api.constrains('account_tag_id', 'account_type')
    def _check_match_criterion(self):
        for rule in self:
            if bool(rule.account_tag_id) == bool(rule.account_type):
                raise ValidationError(_(
                    'Set exactly one match criterion: an account tag OR an '
                    'account type.'))

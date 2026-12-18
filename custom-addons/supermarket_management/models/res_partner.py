# -*- coding: utf-8 -*-
from urllib.parse import quote

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class ResPartner(models.Model):
    _inherit = 'res.partner'

    supermarket_currency_id = fields.Many2one(
        'res.currency', string='Debt Currency',
        related='company_id.currency_id', readonly=True)
    supermarket_credit_limit = fields.Monetary(
        string='Supermarket Credit Limit',
        currency_field='supermarket_currency_id',
        default=0.0,
        help='Maximum debt this customer may carry at the store. '
             'Zero means no limit has been set.')
    supermarket_debt_balance = fields.Monetary(
        string='Debt Balance', currency_field='supermarket_currency_id',
        compute='_compute_supermarket_debt', search='_search_debt_balance',
        help='Open receivable balance from posted customer invoices '
             '(the accounting ledger is the single source of truth — '
             'no parallel debt ledger is kept).')
    supermarket_debt_current = fields.Monetary(
        string='Current (up to 30 days)',
        currency_field='supermarket_currency_id',
        compute='_compute_supermarket_debt')
    supermarket_debt_30 = fields.Monetary(
        string='Overdue 31–60 Days',
        currency_field='supermarket_currency_id',
        compute='_compute_supermarket_debt')
    supermarket_debt_60 = fields.Monetary(
        string='Overdue Over 60 Days',
        currency_field='supermarket_currency_id',
        compute='_compute_supermarket_debt')
    supermarket_over_limit = fields.Boolean(
        string='Over Credit Limit', compute='_compute_supermarket_debt',
        search='_search_over_limit')

    def _supermarket_receivable_lines(self):
        return self.env['account.move.line'].search([
            ('partner_id', 'in', self.ids),
            ('account_type', '=', 'asset_receivable'),
            ('parent_state', '=', 'posted'),
            ('amount_residual', '!=', 0),
        ])

    @api.depends('supermarket_credit_limit')
    def _compute_supermarket_debt(self):
        today = fields.Date.context_today(self)
        lines = self._supermarket_receivable_lines()
        by_partner = {}
        for line in lines:
            by_partner.setdefault(line.partner_id.id, []).append(line)
        for partner in self:
            balance = current = over30 = over60 = 0.0
            for line in by_partner.get(partner.id, []):
                due = line.date_maturity or line.date
                overdue_days = (today - due).days if due else 0
                amount = line.amount_residual
                balance += amount
                if overdue_days <= 30:
                    current += amount
                elif overdue_days <= 60:
                    over30 += amount
                else:
                    over60 += amount
            partner.supermarket_debt_balance = balance
            partner.supermarket_debt_current = current
            partner.supermarket_debt_30 = over30
            partner.supermarket_debt_60 = over60
            partner.supermarket_over_limit = bool(
                partner.supermarket_credit_limit > 0
                and balance > partner.supermarket_credit_limit)

    def _debt_partner_amounts(self):
        """{partner_id: total residual} for partners with open debt."""
        groups = self.env['account.move.line']._read_group(
            [('account_type', '=', 'asset_receivable'),
             ('parent_state', '=', 'posted'),
             ('amount_residual', '!=', 0)],
            ['partner_id'], ['amount_residual:sum'])
        result = {}
        for group in groups:
            key = group[0]
            pid = key.id if hasattr(key, 'id') else key
            if pid:
                result[pid] = group[1]
        return result

    def _search_debt_balance(self, operator, value):
        amounts = self._debt_partner_amounts()
        ops = {
            '>': lambda a: a > value, '>=': lambda a: a >= value,
            '<': lambda a: a < value, '<=': lambda a: a <= value,
            '=': lambda a: a == value, '!=': lambda a: a != value,
        }
        if operator not in ops:
            return NotImplemented
        ids = [pid for pid, amt in amounts.items() if ops[operator](amt)]
        if operator in ('<', '<=', '!=') and value > 0:
            # partners without any open line have a balance of zero
            all_ids = self.env['res.partner'].search([]).ids
            ids = list(set(ids) | {pid for pid in all_ids
                                   if pid not in amounts
                                   and ops[operator](0.0)})
        return [('id', 'in', ids)]

    def _search_over_limit(self, operator, value):
        amounts = self._debt_partner_amounts()
        partners = self.env['res.partner'].search(
            [('supermarket_credit_limit', '>', 0)])
        ids = [p.id for p in partners
               if amounts.get(p.id, 0.0) > p.supermarket_credit_limit]
        if operator == '=' and not value or operator == '!=' and value:
            return [('id', 'not in', ids)]
        return [('id', 'in', ids)]

    # ------------------------------------------------------------------
    # WhatsApp debt reminder
    # ------------------------------------------------------------------
    def _supermarket_whatsapp_number(self):
        """Best phone for WhatsApp, normalized to wa.me digits."""
        self.ensure_one()
        raw = self.phone or ''
        digits = ''.join(ch for ch in raw if ch.isdigit())
        if digits.startswith('00'):
            digits = digits[2:]
        elif digits.startswith('0'):
            digits = '967' + digits[1:]
        elif len(digits) == 9:
            digits = '967' + digits
        return digits

    def _supermarket_reminder_text(self):
        self.ensure_one()
        company = self.env.company
        currency = self.supermarket_currency_id or company.currency_id
        return _(
            'Peace be upon you %(name)s, a friendly reminder from '
            '%(store)s: your current balance is %(balance)s %(currency)s. '
            'Thank you for shopping with us.',
            name=self.name, store=company.name,
            balance='{:,.2f}'.format(self.supermarket_debt_balance),
            currency=currency.name if currency else '')

    def action_supermarket_debt_reminder(self):
        """Open the one-tap WhatsApp reminder composer for this customer.

        The composer is this module's own wizard (prefilled phone +
        Arabic reminder with the live balance). It opens WhatsApp via
        a wa.me link, so it works whether or not flousflow_whatsapp
        is installed; actual sending happens in WhatsApp itself (or
        through a paired flousflow number from the conversation UI).
        """
        self.ensure_one()
        wizard = self.env['supermarket.debt.reminder'].create({
            'partner_id': self.id,
            'phone': self._supermarket_whatsapp_number(),
            'message': self._supermarket_reminder_text(),
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('WhatsApp Debt Reminder'),
            'res_model': 'supermarket.debt.reminder',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_supermarket_open_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Open Invoices'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('partner_id', '=', self.id),
                       ('move_type', '=', 'out_invoice'),
                       ('state', '=', 'posted'),
                       ('payment_state', 'in', ('not_paid', 'partial'))],
        }


class SupermarketDebtReminder(models.TransientModel):
    _name = 'supermarket.debt.reminder'
    _description = 'WhatsApp Debt Reminder'

    partner_id = fields.Many2one('res.partner', string='Customer',
                                 required=True)
    phone = fields.Char(string='WhatsApp Number')
    message = fields.Text(string='Message', required=True)

    def action_open_whatsapp(self):
        self.ensure_one()
        digits = ''.join(ch for ch in (self.phone or '') if ch.isdigit())
        if not digits:
            raise UserError(_(
                'This customer has no phone number. Add a mobile or '
                'phone number on the customer card first.'))
        url = 'https://wa.me/%s?text=%s' % (digits, quote(self.message))
        return {
            'type': 'ir.actions.act_url',
            'url': url,
            'target': 'new',
        }

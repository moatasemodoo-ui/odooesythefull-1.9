# -*- coding: utf-8 -*-
"""Internal transfer between the workshop journals — owner addition
(2026-11-27): «تحويل محفظه».

Moves money between «يومية المنجرة» (cash) and «محفظة المنجرة»
(e-wallet) — or any two company cash/bank journals — the standard
Odoo way: a pair of real account.payments (outbound from the source
journal, inbound to the destination journal) whose counterpart is
the company's internal transfer account.  Both payments are posted,
the two transfer-account lines are reconciled against each other
(the transfer account nets to zero), and the pair is linked via
``paired_internal_transfer_payment_id`` exactly like core's own
internal transfers.
"""
from odoo import api, fields, models
from odoo.exceptions import UserError


class CarpentryJournalTransfer(models.TransientModel):
    _name = 'carpentry.journal.transfer'
    _description = 'تحويل بين اليوميات'

    amount = fields.Float('المبلغ', required=True)
    journal_from_id = fields.Many2one(
        'account.journal', 'من يومية',
        domain="[('type', 'in', ('cash', 'bank'))]", required=True,
        default=lambda self: self.env[
            'carpentry.workshop.setup'].ensure_journal(
            self.env.company).id)
    journal_to_id = fields.Many2one(
        'account.journal', 'إلى يومية',
        domain="[('type', 'in', ('cash', 'bank'))]", required=True,
        default=lambda self: self.env[
            'carpentry.workshop.setup'].ensure_wallet_journal(
            self.env.company).id)
    date = fields.Date(
        'التاريخ', default=fields.Date.context_today, required=True)
    note = fields.Char('ملاحظة')
    payment_out_id = fields.Many2one(
        'account.payment', 'دفعة الصرف', readonly=True)
    payment_in_id = fields.Many2one(
        'account.payment', 'دفعة القبض', readonly=True)

    def action_transfer(self):
        self.ensure_one()
        if self.amount <= 0:
            raise UserError('أدخل مبلغاً أكبر من صفر للتحويل.')
        if self.journal_from_id == self.journal_to_id:
            raise UserError(
                'اختر يوميتين مختلفتين: لا يمكن التحويل لنفس اليومية.')
        company = self.env.company
        transfer_account = company.transfer_account_id
        if not transfer_account:
            raise UserError(
                'حساب التحويل الداخلي غير مضبوط لهذه الشركة. '
                'اضبطه من المحاسبة ← الإعدادات ← «حساب التحويل '
                'الداخلي» ثم أعد المحاولة.')
        memo = self.note or 'تحويل بين اليوميات'
        partner = company.partner_id
        Payment = self.env['account.payment']
        pay_out = Payment.create({
            'payment_type': 'outbound',
            'partner_type': 'supplier',
            'partner_id': partner.id,
            'amount': self.amount,
            'journal_id': self.journal_from_id.id,
            'date': self.date,
            'memo': memo,
            'company_id': company.id,
        })
        pay_out.destination_account_id = transfer_account.id
        pay_out.action_post()
        pay_in = Payment.create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': partner.id,
            'amount': self.amount,
            'journal_id': self.journal_to_id.id,
            'date': self.date,
            'memo': memo,
            'company_id': company.id,
        })
        pay_in.destination_account_id = transfer_account.id
        pay_in.action_post()
        # Link the pair like core's internal transfers do, and
        # reconcile the two transfer-account lines so the
        # intermediary account nets to zero with a full reconcile.
        pay_out.paired_internal_transfer_payment_id = pay_in.id
        pay_in.paired_internal_transfer_payment_id = pay_out.id
        lines = (pay_out.move_id.line_ids + pay_in.move_id.line_ids) \
            .filtered(lambda l: l.account_id == transfer_account)
        if len(lines) == 2 and not lines.full_reconcile_id:
            lines.reconcile()
        self.payment_out_id = pay_out.id
        self.payment_in_id = pay_in.id
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.payment',
            'res_id': pay_out.id,
            'view_mode': 'form',
            'target': 'current',
        }

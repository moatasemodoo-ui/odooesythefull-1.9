from odoo import api, fields, models, _
from odoo.exceptions import UserError


class AccountPayment(models.Model):
    _inherit = 'account.payment'

    representative_id = fields.Many2one(
        'flousflow.receipt.representative',
        string='مندوب التحصيل',
        check_company=True,
        copy=False,
    )
    receipt_number = fields.Integer(
        string='رقم سند القبض',
        copy=False,
        help='أدخل رقم السند يدوياً. يصبح إلزامياً عند اختيار مندوب تحصيل.',
    )

    def init(self):
        # Protect against duplicate manually-entered receipt numbers, including
        # two users posting at nearly the same time. Zero means no number.
        self.env.cr.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS account_payment_receipt_rep_number_uniq
            ON account_payment (representative_id, receipt_number)
            WHERE representative_id IS NOT NULL
              AND receipt_number IS NOT NULL
              AND receipt_number > 0
        """)

    def write(self, vals):
        protected = {'representative_id', 'receipt_number'} & set(vals)
        if protected and any(payment.state != 'draft' for payment in self):
            raise UserError(_('لا يمكن تعديل المندوب أو رقم السند بعد ترحيل سند القبض.'))
        return super().write(vals)

    def action_post(self):
        # Validate before posting. Any validation error leaves the payment in draft.
        for payment in self:
            if payment.payment_type != 'inbound' or payment.partner_type != 'customer':
                continue

            representative = payment.representative_id
            number = payment.receipt_number

            # A receipt number is required only when a configured representative
            # (a record in the receipt-book setup) has been selected.
            if not representative:
                continue

            if representative.company_id != payment.company_id:
                raise UserError(_('شركة المندوب لا تطابق شركة سند القبض.'))
            if not representative.active:
                raise UserError(_('مندوب التحصيل غير نشط.'))
            if not number or number < 1:
                raise UserError(_('رقم سند القبض إلزامي عند اختيار مندوب التحصيل. أدخل الرقم يدوياً.'))
            if number < representative.start_number or number > representative.end_number:
                raise UserError(_(
                    'رقم السند خارج نطاق دفتر المندوب. النطاق المسموح: من %(start)s إلى %(end)s.',
                    start=representative.start_number,
                    end=representative.end_number,
                ))

            duplicate = self.search_count([
                ('id', '!=', payment.id),
                ('representative_id', '=', representative.id),
                ('receipt_number', '=', number),
            ])
            if duplicate:
                raise UserError(_('رقم السند مستخدم مسبقاً لهذا المندوب. أدخل رقماً آخر.'))

        return super().action_post()

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class FlousFlowReceiptRepresentative(models.Model):
    _name = 'flousflow.receipt.representative'
    _description = 'مندوبو التحصيل ودفاتر سندات القبض'
    _order = 'name'

    name = fields.Char(string='اسم المندوب', required=True)
    code = fields.Char(string='الرمز', required=True)
    company_id = fields.Many2one(
        'res.company', string='الشركة', required=True,
        default=lambda self: self.env.company,
    )
    start_number = fields.Integer(string='رقم البداية', required=True, default=1)
    end_number = fields.Integer(string='رقم النهاية', required=True, default=100)
    next_number = fields.Integer(string='الرقم التالي', required=True, default=1, readonly=True)
    remaining_count = fields.Integer(string='الأرقام المتبقية', compute='_compute_remaining_count')
    active = fields.Boolean(default=True, string='نشط')

    _receipt_rep_code_company_uniq = models.Constraint(
        'unique(code, company_id)',
        'رمز المندوب مستخدم مسبقاً في هذه الشركة.',
    )

    @api.depends('end_number', 'next_number')
    def _compute_remaining_count(self):
        for rec in self:
            rec.remaining_count = max(rec.end_number - rec.next_number + 1, 0)

    @api.constrains('start_number', 'end_number')
    def _check_range(self):
        for rec in self:
            if rec.start_number < 1 or rec.end_number < rec.start_number:
                raise ValidationError(_('يجب أن يكون رقم النهاية أكبر من أو يساوي رقم البداية، وأن يكون الرقمان موجبين.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            start = vals.get('start_number', 1)
            vals['next_number'] = start
        return super().create(vals_list)

    def write(self, vals):
        if 'next_number' in vals and not self.env.context.get('allow_receipt_counter_update'):
            raise UserError(_('لا يمكن تعديل الرقم التالي يدوياً.'))
        range_changed = 'start_number' in vals or 'end_number' in vals
        if range_changed:
            for rec in self:
                if rec.next_number <= rec.end_number:
                    raise UserError(_('لا يمكن تغيير نطاق الدفتر قبل استهلاك أرقامه بالكامل.'))
            vals = dict(vals)
            vals['next_number'] = vals.get('start_number', self[:1].start_number if self else 1)
            return super(FlousFlowReceiptRepresentative, self.with_context(allow_receipt_counter_update=True)).write(vals)
        return super().write(vals)

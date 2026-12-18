# -*- coding: utf-8 -*-
from odoo import api, fields, models


class EsyClinicService(models.Model):
    """Clinic service (خدمة العيادة).

    Stage 3 (19.0.5.0.0): a priced service the clinic sells —
    كشف، مراجعة، إجراء… Each service is backed by a standard
    Odoo service PRODUCT (auto-created and kept in sync), so the
    visit's invoice lines are ordinary accounting lines: income
    accounts, taxes and sales reporting all come from the existing
    accounting setup instead of a parallel clinic ledger.
    """

    _name = 'esy.clinic.service'
    _description = 'خدمة العيادة'
    _order = 'kind, name'

    name = fields.Char(string='اسم الخدمة', required=True)
    kind = fields.Selection(
        [('first', 'كشف'), ('followup', 'مراجعة'),
         ('other', 'خدمة إضافية')],
        string='النوع', default='other', required=True,
        help='خدمة «كشف» تُزرع تلقائيًا في زيارات الكشف، و«مراجعة» '
             'في زيارات المراجعة — يفضَّل ما خُصّص للطبيب نفسه.')
    price = fields.Float(string='السعر', default=0.0)
    duration = fields.Float(
        string='المدة الافتراضية (ساعات)', default=0.5)
    doctor_id = fields.Many2one(
        'esy.clinic.doctor', string='طبيب مخصص',
        help='اتركه فارغًا لخدمة عامة لكل الأطباء.')
    product_id = fields.Many2one(
        'product.product', string='منتج المحاسبة', readonly=True,
        copy=False,
        help='منتج خدمة يُنشأ تلقائيًا في المحاسبة ويُستخدم في '
             'سطور الفواتير.')
    active = fields.Boolean(string='مفعّلة', default=True)

    def _ensure_product(self):
        Product = self.env['product.product']
        for service in self:
            if service.product_id:
                if service.product_id.name != service.name \
                        or service.product_id.list_price != service.price:
                    service.product_id.write({
                        'name': service.name,
                        'list_price': service.price,
                    })
            else:
                service.product_id = Product.create({
                    'name': service.name,
                    'type': 'service',
                    'list_price': service.price,
                    'sale_ok': True,
                    'purchase_ok': False,
                })

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._ensure_product()
        return records

    def write(self, vals):
        res = super().write(vals)
        if 'name' in vals or 'price' in vals:
            self._ensure_product()
        return res

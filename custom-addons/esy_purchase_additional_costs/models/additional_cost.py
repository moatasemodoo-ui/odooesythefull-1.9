import hashlib
import json

from odoo import api, fields, models, _
from odoo.exceptions import UserError


COST_TYPES = [
    ('shipping', 'الشحن والنقل'),
    ('customs', 'الجمارك والتخليص'),
    ('insurance', 'التأمين'),
    ('handling', 'التحميل والتنزيل'),
    ('other', 'أخرى'),
]

SPLIT_METHODS = [
    ('quantity', 'حسب الكمية'),
    ('value', 'حسب قيمة الشراء'),
    ('equal', 'بالتساوي'),
    ('weight', 'حسب الوزن'),
    ('volume', 'حسب الحجم'),
]

CORE_SPLIT_METHOD = {
    'quantity': 'by_quantity',
    'value': 'by_current_cost_price',
    'equal': 'equal',
    'weight': 'by_weight',
    'volume': 'by_volume',
}

TYPE_PRODUCT_CODE = {
    'shipping': 'ESY-COST-SHIPPING',
    'customs': 'ESY-COST-CUSTOMS',
    'insurance': 'ESY-COST-INSURANCE',
    'handling': 'ESY-COST-HANDLING',
    'other': 'ESY-COST-OTHER',
}

# Keywords used to guess the cost type of an imported service-bill line.
COST_TYPE_KEYWORDS = [
    ('customs', ('جمارك', 'تخليص', 'customs', 'duty', 'duties')),
    ('insurance', ('تأمين', 'تامين', 'insurance')),
    ('handling', ('تحميل', 'تنزيل', 'مناولة', 'handling', 'loading', 'unloading')),
    ('shipping', ('شحن', 'نقل', 'freight', 'shipping', 'transport', 'delivery')),
]


def guess_cost_type(text):
    text = (text or '').lower()
    for cost_type, keywords in COST_TYPE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return cost_type
    return 'other'


def product_for_type(env, cost_type):
    return env['product.product'].search(
        [('default_code', '=', TYPE_PRODUCT_CODE[cost_type])], limit=1)


def default_expense_account(env, company):
    account = env['account.account'].search([
        ('company_ids', 'in', company.id),
        ('code', '=', '600000'),
    ], limit=1)
    if not account:
        account = env['account.account'].search([
            ('company_ids', 'in', company.id),
            ('account_type', '=', 'expense'),
        ], limit=1)
    return account


def service_bill_cost_line_vals(env, bills, tax_mode, target_currency, company,
                               existing_source_line_ids):
    """Build cost-line values from service vendor bills.

    Returns (vals_list, skipped_count). Lines already imported (same source
    invoice line) are skipped, never duplicated. Amounts are converted from
    each bill's currency to ``target_currency`` at the bill date; refund
    bills produce negative amounts.
    """
    vals_list = []
    skipped = 0
    sequence = 10
    for bill in bills:
        sign = -1 if bill.move_type == 'in_refund' else 1
        bill_date = bill.invoice_date or bill.date or fields.Date.context_today(env.user)
        for line in bill.invoice_line_ids:
            if line.display_type in ('line_section', 'line_note'):
                continue
            if line.id in existing_source_line_ids:
                skipped += 1
                continue
            amount = line.price_subtotal if tax_mode == 'untaxed' else line.price_total
            amount = sign * amount
            if bill.currency_id != target_currency:
                amount = bill.currency_id._convert(
                    amount, target_currency, company, bill_date)
            description = (line.name or '').split('\n')[0].strip()
            if not description and line.product_id:
                description = line.product_id.display_name
            guess_text = ' '.join(filter(None, [
                description,
                line.product_id.name if line.product_id else '',
                line.product_id.default_code if line.product_id else '',
            ]))
            cost_type = guess_cost_type(guess_text)
            product = line.product_id if (
                line.product_id and line.product_id.type == 'service'
            ) else product_for_type(env, cost_type)
            account = line.account_id or default_expense_account(env, company)
            vals_list.append({
                'sequence': sequence,
                'cost_type': cost_type,
                'name': description or dict(COST_TYPES)[cost_type],
                'product_id': product.id if product else False,
                'account_id': account.id if account else False,
                'vendor_bill_id': bill.id,
                'source_move_line_id': line.id,
                'split_method': 'value',
                'amount_currency': amount,
            })
            sequence += 10
    return vals_list, skipped


class EsyPurchaseAdditionalCost(models.Model):
    _name = 'esy.purchase.additional.cost'
    _description = 'عملية التكاليف الإضافية للمشتريات'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char('المرجع', default='جديد', readonly=True, copy=False, tracking=True)
    date = fields.Date('التاريخ', default=fields.Date.context_today, required=True, tracking=True)
    purchase_order_id = fields.Many2one(
        'purchase.order', 'أمر الشراء', required=True, tracking=True,
        domain="[('state', 'in', ('purchase', 'done'))]")
    vendor_bill_id = fields.Many2one(
        'account.move', 'فاتورة المورد', tracking=True,
        domain="[('move_type', '=', 'in_invoice')]")
    service_bill_ids = fields.Many2many(
        'account.move', 'esy_additional_cost_service_bill_rel',
        'operation_id', 'bill_id', string='فواتير الخدمات', tracking=True,
        domain="[('move_type', 'in', ('in_invoice', 'in_refund')),"
               " ('state', 'in', ('draft', 'posted')),"
               " ('company_id', '=', company_id),"
               " ('id', '!=', vendor_bill_id)]",
        help='فواتير الخدمات (شحن، جمارك، تأمين...) التي تُحمَّل على منتجات أمر '
             'الشراء. يمكن تحديد أكثر من فاتورة، ثم إنشاء بنود التكلفة منها '
             'تلقائياً. إزالة فاتورة من التحديد لا تحذف البنود التي أُنشئت '
             'منها؛ تبقى البنود قابلة للتعديل والحذف يدوياً.')
    picking_ids = fields.Many2many('stock.picking', string='الاستلامات المخزنية', tracking=True)
    selected_purchase_line_ids = fields.Many2many(
        'purchase.order.line', string='أصناف أمر الشراء المحددة')
    apply_scope = fields.Selection(
        [('all', 'كامل أمر الشراء'), ('selected', 'أصناف محددة')],
        string='نطاق التحميل', default='all', required=True)
    currency_id = fields.Many2one(
        'res.currency', 'عملة التكاليف', required=True,
        default=lambda self: self.env.company.currency_id)
    company_currency_id = fields.Many2one(
        'res.currency', 'عملة الشركة', related='company_id.currency_id', readonly=True)
    company_id = fields.Many2one(
        'res.company', 'الشركة', required=True, default=lambda self: self.env.company)
    tax_mode = fields.Selection(
        [('untaxed', 'بدون الضريبة القابلة للاسترداد'),
         ('total', 'شامل الضريبة')],
        string='معالجة الضريبة', default='untaxed', required=True,
        help='عند جلب المبلغ من فاتورة مستقلة: بدون الضريبة هو الافتراضي، أو شامل الضريبة عند اختيار ذلك.')
    state = fields.Selection(
        [('draft', 'مسودة'), ('preview', 'معاينة'), ('done', 'منفذة'),
         ('cancelled', 'ملغاة')],
        string='الحالة', default='draft', readonly=True, tracking=True)
    cost_line_ids = fields.One2many(
        'esy.purchase.additional.cost.line', 'operation_id', 'بنود التكلفة')
    result_line_ids = fields.One2many(
        'esy.purchase.additional.cost.result', 'operation_id', 'نتائج التوزيع')
    landed_cost_id = fields.Many2one(
        'stock.landed.cost', 'التكلفة الإضافية المخزنية', readonly=True, copy=False)
    account_move_id = fields.Many2one(
        'account.move', 'القيد المحاسبي', related='landed_cost_id.account_move_id',
        readonly=True)
    reversal_landed_cost_id = fields.Many2one(
        'stock.landed.cost', 'التكلفة العكسية', readonly=True, copy=False)
    reversal_move_id = fields.Many2one(
        'account.move', 'قيد الإلغاء', related='reversal_landed_cost_id.account_move_id',
        readonly=True)
    amount_total_currency = fields.Monetary(
        'إجمالي التكاليف', currency_field='currency_id',
        compute='_compute_amounts', store=True)
    amount_total = fields.Monetary(
        'الإجمالي بعملة الشركة', currency_field='company_currency_id',
        compute='_compute_amounts', store=True)
    partner_id = fields.Many2one(
        'res.partner', 'المورد', compute='_compute_purchase_summary',
        help='مورد فاتورة الشراء المرتبطة، أو مورد أمر الشراء عند عدم وجود فاتورة.')
    purchase_amount_untaxed = fields.Monetary(
        'إجمالي قيمة الشراء بدون الضريبة', currency_field='company_currency_id',
        compute='_compute_purchase_summary',
        help='القيمة بدون الضريبة بعملة الشركة: من فاتورة المورد المرتبطة '
             'إن وجدت، وإلا من أمر الشراء.')
    purchase_amount_source = fields.Selection(
        [('bill', 'من فاتورة المورد'), ('purchase_order', 'من أمر الشراء')],
        string='مصدر إجمالي قيمة الشراء', compute='_compute_purchase_summary')
    signature = fields.Char('بصمة العملية', readonly=True, copy=False, index=True)
    note = fields.Text('ملاحظات')

    @api.depends('cost_line_ids.amount_currency', 'cost_line_ids.amount_company')
    def _compute_amounts(self):
        for operation in self:
            operation.amount_total_currency = sum(
                operation.cost_line_ids.mapped('amount_currency'))
            operation.amount_total = sum(operation.cost_line_ids.mapped('amount_company'))

    @api.depends('vendor_bill_id.partner_id', 'vendor_bill_id.amount_untaxed',
                 'vendor_bill_id.currency_id', 'vendor_bill_id.invoice_date',
                 'vendor_bill_id.date', 'purchase_order_id.partner_id',
                 'purchase_order_id.amount_untaxed',
                 'purchase_order_id.currency_id', 'purchase_order_id.date_order',
                 'company_id', 'date')
    def _compute_purchase_summary(self):
        """Vendor + untaxed purchase value for the report header.

        The untaxed value comes from the linked vendor bill when there is
        one, otherwise from the purchase order; either way it is converted
        to company currency at the source document date.
        """
        for operation in self:
            bill = operation.vendor_bill_id
            order = operation.purchase_order_id
            operation.partner_id = (
                bill.partner_id if bill else order.partner_id)
            if bill:
                operation.purchase_amount_source = 'bill'
                operation.purchase_amount_untaxed = bill.currency_id._convert(
                    bill.amount_untaxed, operation.company_currency_id,
                    operation.company_id,
                    bill.invoice_date or bill.date or operation.date)
            elif order:
                operation.purchase_amount_source = 'purchase_order'
                order_date = order.date_order.date() if order.date_order \
                    else operation.date
                operation.purchase_amount_untaxed = order.currency_id._convert(
                    order.amount_untaxed, operation.company_currency_id,
                    operation.company_id, order_date)
            else:
                operation.purchase_amount_source = False
                operation.purchase_amount_untaxed = 0.0

    def get_cost_type_totals(self):
        """Subtotal per additional-cost type, all types, zeros included.

        Returns a list of {'cost_type', 'label', 'amount'} dicts in
        COST_TYPES order; amounts are in company currency.
        """
        self.ensure_one()
        totals = {cost_type: 0.0 for cost_type, _label in COST_TYPES}
        for line in self.cost_line_ids:
            totals[line.cost_type] += line.amount_company
        return [{'cost_type': cost_type, 'label': label,
                 'amount': totals[cost_type]}
                for cost_type, label in COST_TYPES]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'جديد') == 'جديد':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'esy.purchase.additional.cost') or 'جديد'
        return super().create(vals_list)

    def _make_signature(self):
        self.ensure_one()
        payload = {
            'po': self.purchase_order_id.id,
            'bill': self.vendor_bill_id.id,
            'scope': self.apply_scope,
            'lines': sorted(self.selected_purchase_line_ids.ids),
            'costs': sorted(
                (line.cost_type, line.name, round(line.amount_company, 2),
                 line.split_method, line.account_id.id, line.vendor_bill_id.id)
                for line in self.cost_line_ids),
        }
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()

    def action_resume_wizard(self):
        """Reopen the wizard populated from this draft/preview operation so
        preview and apply continue from the saved details, amounts and
        products instead of a fresh empty wizard."""
        self.ensure_one()
        if self.state not in ('draft', 'preview'):
            raise UserError(_('لا يمكن متابعة عملية منفذة أو ملغاة.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('إضافة التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_operation_id': self.id,
                'default_purchase_order_id': self.purchase_order_id.id,
                'default_vendor_bill_id': self.vendor_bill_id.id,
                'default_service_bill_ids': [(6, 0, self.service_bill_ids.ids)],
                'default_picking_ids': [(6, 0, self.picking_ids.ids)],
                'default_apply_scope': self.apply_scope,
                'default_selected_purchase_line_ids': [
                    (6, 0, self.selected_purchase_line_ids.ids)],
                'default_currency_id': self.currency_id.id,
                'default_tax_mode': self.tax_mode,
                'default_cost_line_ids': [(0, 0, {
                    'sequence': line.sequence,
                    'cost_type': line.cost_type,
                    'name': line.name,
                    'product_id': line.product_id.id,
                    'account_id': line.account_id.id,
                    'vendor_bill_id': line.vendor_bill_id.id,
                    'source_move_line_id': line.source_move_line_id.id,
                    'split_method': line.split_method,
                    'amount_currency': line.amount_currency,
                    'amount_company': line.amount_company,
                }) for line in self.cost_line_ids],
            },
        }

    def action_import_service_bills(self):
        self.ensure_one()
        if self.state not in ('draft', 'preview'):
            raise UserError(_('لا يمكن إنشاء بنود من فواتير الخدمات إلا في عملية مسودة.'))
        if not self.service_bill_ids:
            raise UserError(_('حدد فاتورة خدمات واحدة على الأقل أولاً.'))
        existing = set(self.cost_line_ids.mapped('source_move_line_id').ids)
        vals_list, skipped = service_bill_cost_line_vals(
            self.env, self.service_bill_ids, self.tax_mode,
            self.currency_id, self.company_id, existing)
        created = self.env['esy.purchase.additional.cost.line']
        for vals in vals_list:
            bill = self.env['account.move'].browse(vals['vendor_bill_id'])
            bill_date = bill.invoice_date or bill.date or fields.Date.context_today(self)
            amount_company = vals['amount_currency']
            if self.currency_id != self.company_currency_id:
                amount_company = self.currency_id._convert(
                    amount_company, self.company_currency_id,
                    self.company_id, bill_date)
            created |= created.create(dict(
                vals, operation_id=self.id, amount_company=amount_company))
        self.message_post(body=_(
            'أُنشئ %(created)s بند تكلفة تلقائياً من فواتير الخدمات: %(bills)s. '
            'تُرك %(skipped)s بنداً لأنه سبق إنشاؤه من نفس سطر الفاتورة.',
            created=len(created),
            bills='، '.join(self.service_bill_ids.mapped('name')),
            skipped=skipped))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('فواتير الخدمات'),
                'message': _(
                    'أُنشئ %(created)s بند تكلفة، وتُرك %(skipped)s بند مكرر. '
                    'عدّل طريقة توزيع كل بند ثم عاين التوزيع.',
                    created=len(created), skipped=skipped),
                'type': 'success',
                'sticky': False,
                'next': {
                    'type': 'ir.actions.act_window',
                    'res_model': self._name,
                    'res_id': self.id,
                    'view_mode': 'form',
                    'target': 'current',
                },
            },
        }

    def action_open_landed_cost(self):
        self.ensure_one()
        if not self.landed_cost_id:
            raise UserError(_('لا توجد تكلفة مخزنية مرتبطة بعد.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('التكلفة الإضافية المخزنية'),
            'res_model': 'stock.landed.cost',
            'res_id': self.landed_cost_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_open_journal_entry(self):
        self.ensure_one()
        move = self.account_move_id
        if not move:
            raise UserError(_('لا يوجد قيد محاسبي مرتبط. قد تكون فئة المنتج بتقييم دوري لا ينشئ قيداً فورياً.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('القيد المحاسبي'),
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_print_report(self):
        self.ensure_one()
        return self.env.ref(
            'esy_purchase_additional_costs.action_report_additional_costs'
        ).report_action(self)

    def action_cancel_operation(self):
        for operation in self:
            if operation.state in ('draft', 'preview'):
                operation.state = 'cancelled'
                operation.message_post(body=_('أُلغيت العملية قبل التنفيذ.'))
                continue
            if operation.state == 'cancelled':
                continue
            if not operation.landed_cost_id or operation.landed_cost_id.state != 'done':
                raise UserError(_('لا يمكن إلغاء عملية منفذة بلا تكلفة مخزنية معتمدة.'))
            if operation.reversal_landed_cost_id:
                raise UserError(_('سبق إنشاء تكلفة عكسية لهذه العملية.'))
            original = operation.landed_cost_id
            reversal = self.env['stock.landed.cost'].create({
                'date': fields.Date.context_today(self),
                'target_model': 'picking',
                'picking_ids': [(6, 0, original.picking_ids.ids)],
                'vendor_bill_id': original.vendor_bill_id.id,
                'account_journal_id': original.account_journal_id.id,
                'company_id': original.company_id.id,
                'description': _('إلغاء عملية التكاليف الإضافية %s') % operation.name,
            })
            cost_line_map = {}
            for line in original.cost_lines:
                new_line = self.env['stock.landed.cost.lines'].create({
                    'cost_id': reversal.id,
                    'name': _('إلغاء: %s') % (line.name or ''),
                    'product_id': line.product_id.id,
                    'price_unit': -line.price_unit,
                    'split_method': line.split_method,
                    'account_id': line.account_id.id,
                })
                cost_line_map[line.id] = new_line.id
            for line in original.valuation_adjustment_lines:
                self.env['stock.valuation.adjustment.lines'].create({
                    'cost_id': reversal.id,
                    'cost_line_id': cost_line_map.get(line.cost_line_id.id),
                    'move_id': line.move_id.id,
                    'product_id': line.product_id.id,
                    'quantity': line.quantity,
                    'weight': line.weight,
                    'volume': line.volume,
                    'former_cost': line.former_cost + line.additional_landed_cost,
                    'additional_landed_cost': -line.additional_landed_cost,
                })
            reversal.button_validate()
            operation.write({
                'reversal_landed_cost_id': reversal.id,
                'state': 'cancelled',
            })
            operation.message_post(body=_(
                'أُلغيت العملية بتكلفة عكسية %(name)s وفق آلية Odoo الأساسية.',
                name=reversal.name))
        return True


class EsyPurchaseAdditionalCostLine(models.Model):
    _name = 'esy.purchase.additional.cost.line'
    _description = 'بند تكلفة إضافية للمشتريات'
    _order = 'sequence, id'

    operation_id = fields.Many2one(
        'esy.purchase.additional.cost', 'العملية', required=True, ondelete='cascade')
    sequence = fields.Integer('التسلسل', default=10)
    cost_type = fields.Selection(COST_TYPES, 'نوع التكلفة', required=True, default='shipping')
    name = fields.Char('الوصف', required=True)
    product_id = fields.Many2one(
        'product.product', 'منتج الخدمة', required=True,
        domain="[('type', '=', 'service')]")
    account_id = fields.Many2one('account.account', 'حساب التكلفة', required=True)
    vendor_bill_id = fields.Many2one(
        'account.move', 'فاتورة مستقلة', domain="[('move_type', '=', 'in_invoice')]",
        help='فاتورة شركة الشحن أو الجمارك أو غيرها، إن وجدت.')
    source_move_line_id = fields.Many2one(
        'account.move.line', 'سطر فاتورة الخدمات', readonly=True, copy=False,
        help='سطر فاتورة الخدمات الذي أُنشئ منه هذا البند تلقائياً، إن وجد.')
    split_method = fields.Selection(
        SPLIT_METHODS, 'طريقة التوزيع', required=True, default='quantity')
    amount_currency = fields.Monetary(
        'المبلغ', currency_field='currency_id', required=True)
    amount_company = fields.Monetary(
        'المبلغ بعملة الشركة', currency_field='company_currency_id', required=True)
    currency_id = fields.Many2one(
        'res.currency', related='operation_id.currency_id', readonly=True)
    company_currency_id = fields.Many2one(
        'res.currency', related='operation_id.company_currency_id', readonly=True)
    company_id = fields.Many2one(
        'res.company', related='operation_id.company_id', readonly=True)


class EsyPurchaseAdditionalCostResult(models.Model):
    _name = 'esy.purchase.additional.cost.result'
    _description = 'نتيجة توزيع التكاليف الإضافية على صنف'
    _order = 'id'

    operation_id = fields.Many2one(
        'esy.purchase.additional.cost', 'العملية', required=True, ondelete='cascade')
    purchase_line_id = fields.Many2one('purchase.order.line', 'سطر أمر الشراء', required=True)
    product_id = fields.Many2one('product.product', 'الصنف', required=True)
    quantity = fields.Float('الكمية المستلمة', digits='Product Unit of Measure')
    unit_price = fields.Monetary(
        'سعر الشراء الأصلي', currency_field='company_currency_id')
    line_total = fields.Monetary(
        'إجمالي قيمة الصنف', currency_field='company_currency_id')
    share_line_ids = fields.One2many(
        'esy.purchase.additional.cost.share', 'result_id', 'نصيب كل تكلفة')
    shipping_share = fields.Monetary(
        'الشحن والنقل', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    customs_share = fields.Monetary(
        'الجمارك والتخليص', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    insurance_share = fields.Monetary(
        'التأمين', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    handling_share = fields.Monetary(
        'التحميل والتنزيل', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    other_share = fields.Monetary(
        'أخرى', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    total_loaded = fields.Monetary(
        'إجمالي التكاليف المحملة', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    additional_unit_cost = fields.Monetary(
        'التكلفة الإضافية للوحدة', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    final_unit_cost = fields.Monetary(
        'التكلفة النهائية للوحدة', currency_field='company_currency_id',
        compute='_compute_shares', store=True)
    company_currency_id = fields.Many2one(
        'res.currency', related='operation_id.company_currency_id', readonly=True)
    company_id = fields.Many2one(
        'res.company', related='operation_id.company_id', readonly=True)

    @api.depends('share_line_ids.amount_company', 'share_line_ids.cost_type',
                 'quantity', 'unit_price')
    def _compute_shares(self):
        for result in self:
            shares = {cost_type: 0.0 for cost_type, _label in COST_TYPES}
            for share in result.share_line_ids:
                shares[share.cost_type] += share.amount_company
            result.shipping_share = shares['shipping']
            result.customs_share = shares['customs']
            result.insurance_share = shares['insurance']
            result.handling_share = shares['handling']
            result.other_share = shares['other']
            result.total_loaded = sum(shares.values())
            result.additional_unit_cost = (
                result.total_loaded / result.quantity if result.quantity else 0.0)
            result.final_unit_cost = result.unit_price + result.additional_unit_cost


class EsyPurchaseAdditionalCostShare(models.Model):
    _name = 'esy.purchase.additional.cost.share'
    _description = 'نصيب صنف من بند تكلفة إضافية'

    result_id = fields.Many2one(
        'esy.purchase.additional.cost.result', 'نتيجة الصنف',
        required=True, ondelete='cascade')
    cost_line_id = fields.Many2one(
        'esy.purchase.additional.cost.line', 'بند التكلفة', required=True)
    cost_type = fields.Selection(
        COST_TYPES, 'نوع التكلفة', related='cost_line_id.cost_type', readonly=True)
    amount_company = fields.Monetary(
        'النصيب', currency_field='company_currency_id', required=True)
    company_currency_id = fields.Many2one(
        'res.currency', related='result_id.company_currency_id', readonly=True)
    company_id = fields.Many2one(
        'res.company', related='result_id.company_id', readonly=True)


class StockLandedCost(models.Model):
    _inherit = 'stock.landed.cost'

    def _esy_avco_snapshot(self):
        """Capture AVCO state before validation.

        Returns {product_id: (standard_price, qty_available,
        loaded_remaining)} for average-cost products, where
        loaded_remaining is the part of the additional cost attributable
        to quantity still in stock (additional * remaining / received),
        mirroring the valuation journal core posts.
        """
        self.ensure_one()
        snapshot = {}
        for line in self.valuation_adjustment_lines:
            product = line.product_id
            if product.cost_method != 'average' or product.lot_valuated:
                continue
            if not line.quantity:
                continue
            remaining_ratio = line.move_id.remaining_qty / line.quantity
            loaded_remaining = line.additional_landed_cost * remaining_ratio
            if product.id in snapshot:
                std_before, qty_available, loaded = snapshot[product.id]
                snapshot[product.id] = (
                    std_before, qty_available, loaded + loaded_remaining)
            else:
                product_company = product.with_company(self.company_id)
                snapshot[product.id] = (
                    product_company.standard_price,
                    product_company.qty_available,
                    loaded_remaining)
        return snapshot

    def _esy_apply_avco_update(self, snapshot):
        """Make AVCO standard_price absorb the loaded cost when core did not.

        Core button_validate recomputes AVCO by replaying moves
        (_set_value -> _update_standard_price -> _run_average_batch), but
        the replay skips every move dated on/before the last manual
        product.value entry. A product created with a standard_price in
        the same transaction/second as its receipt therefore never
        absorbs the landed cost (proven live: PAC/00014). The direct
        standard_price increment in core button_validate is commented
        out in Odoo 19.

        Semantics: only the loaded amount attributable to quantity still
        in stock raises the running AVCO
        (new = old + loaded_remaining / qty_available). The portion
        attributable to quantity already sold/scrapped stays in the
        expense account as the COGS catch-up, exactly matching the
        valuation journal core posts. If core already moved the price
        (replay worked), do nothing, so the cost is never counted twice.
        Writing standard_price without disable_auto_revaluation records
        a product.value entry, so future AVCO replays open from the
        corrected cost. FIFO needs no help: its standard_price is
        total_value / qty_available from remaining move values, which
        already include landed costs. Lot-valuated products are left to
        core lot valuation.
        """
        self.ensure_one()
        for product_id, (std_before, qty_available, loaded_remaining) \
                in snapshot.items():
            if qty_available <= 0 or not loaded_remaining:
                continue
            product = self.env['product.product'].browse(
                product_id).with_company(self.company_id)
            if abs(product.standard_price - std_before) > 1e-9:
                # Core replay already updated the AVCO; never double-count.
                continue
            new_price = std_before + loaded_remaining / qty_available
            product.sudo().standard_price = new_price
            self.message_post(body=_(
                'حُدّثت تكلفة المنتج %(product)s (AVCO) من %(old)s إلى '
                '%(new)s بعد تحميل التكاليف الإضافية على الكمية المتبقية.',
                product=product.display_name,
                old=round(std_before, 4), new=round(new_price, 4)))

    def button_validate(self):
        self._check_can_validate()
        costs_without_lines = self.filtered(
            lambda cost: not cost.valuation_adjustment_lines)
        if costs_without_lines:
            costs_without_lines.compute_landed_cost()
        snapshots = {cost.id: cost._esy_avco_snapshot() for cost in self}
        result = super().button_validate()
        for cost in self:
            cost._esy_apply_avco_update(snapshots[cost.id])
        return result


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    esy_additional_cost_ids = fields.One2many(
        'esy.purchase.additional.cost', 'purchase_order_id', 'عمليات التكاليف الإضافية')
    esy_additional_cost_count = fields.Integer(
        'عدد عمليات التكاليف الإضافية', compute='_compute_esy_additional_cost_count')

    @api.depends('esy_additional_cost_ids')
    def _compute_esy_additional_cost_count(self):
        for order in self:
            order.esy_additional_cost_count = len(order.esy_additional_cost_ids)

    def action_open_additional_costs_wizard(self):
        self.ensure_one()
        if self.state not in ('purchase', 'done'):
            raise UserError(_('اعتمد أمر الشراء أولاً.'))
        bills = self.invoice_ids.filtered(
            lambda move: move.move_type == 'in_invoice' and move.state != 'cancel')
        if not bills:
            raise UserError(_('أنشئ فاتورة المورد أولاً، ثم أضف التكاليف الإضافية.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('إضافة التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_purchase_order_id': self.id,
                'default_vendor_bill_id': bills.sorted('id')[-1].id,
            },
        }

    def action_view_additional_cost_operations(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('عمليات التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost',
            'view_mode': 'list,form',
            'domain': [('purchase_order_id', '=', self.id)],
            'context': {'default_purchase_order_id': self.id},
        }


class AccountMove(models.Model):
    _inherit = 'account.move'

    esy_additional_cost_ids = fields.One2many(
        'esy.purchase.additional.cost', 'vendor_bill_id', 'عمليات التكاليف الإضافية')
    esy_additional_cost_count = fields.Integer(
        'عدد عمليات التكاليف الإضافية', compute='_compute_esy_additional_cost_count')
    esy_additional_costs_loaded = fields.Boolean(
        'حُمّلت التكاليف الإضافية', compute='_compute_esy_additional_costs_loaded',
        help='صحيح عند وجود عملية تكاليف إضافية منفذة لهذه الفاتورة؛ '
             'عندها يختفي زر إضافة التكاليف الإضافية.')

    @api.depends('esy_additional_cost_ids.state')
    def _compute_esy_additional_costs_loaded(self):
        for move in self:
            move.esy_additional_costs_loaded = any(
                operation.state == 'done'
                for operation in move.esy_additional_cost_ids)

    @api.depends('esy_additional_cost_ids')
    def _compute_esy_additional_cost_count(self):
        for move in self:
            move.esy_additional_cost_count = len(move.esy_additional_cost_ids)

    def _esy_related_purchase_order(self):
        self.ensure_one()
        if self.purchase_id:
            return self.purchase_id
        return self.invoice_line_ids.mapped('purchase_line_id.order_id')[:1]

    def action_open_additional_costs_wizard(self):
        self.ensure_one()
        if self.move_type != 'in_invoice':
            raise UserError(_('التكاليف الإضافية متاحة من فاتورة مورد.'))
        order = self._esy_related_purchase_order()
        if not order:
            raise UserError(_('اربط فاتورة المورد بأمر شراء أولاً.'))
        # Resume what was created before: an existing draft/preview
        # operation for this bill opens with its full details, amounts
        # and products instead of a fresh empty wizard.
        Operation = self.env['esy.purchase.additional.cost']
        drafts = Operation.search([
            ('vendor_bill_id', '=', self.id),
            ('state', 'in', ('draft', 'preview')),
        ], order='write_date desc, id desc')
        if not drafts:
            drafts = Operation.search([
                ('purchase_order_id', '=', order.id),
                ('vendor_bill_id', '=', False),
                ('state', 'in', ('draft', 'preview')),
            ], order='write_date desc, id desc')
        if drafts:
            operation = drafts[0]
            if len(drafts) > 1:
                operation.message_post(body=_(
                    'توجد عمليات مسودة أخرى لهذه الفاتورة: %s. '
                    'فُتحت الأحدث، وباقي العمليات من زر التكاليف الإضافية.')
                    % '، '.join(drafts[1:].mapped('name')))
            return {
                'type': 'ir.actions.act_window',
                'name': _('عملية التكاليف الإضافية'),
                'res_model': 'esy.purchase.additional.cost',
                'res_id': operation.id,
                'view_mode': 'form',
                'target': 'current',
            }
        return {
            'type': 'ir.actions.act_window',
            'name': _('إضافة التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_purchase_order_id': order.id,
                'default_vendor_bill_id': self.id,
            },
        }

    def action_view_additional_cost_operations(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('عمليات التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost',
            'view_mode': 'list,form',
            'domain': [('vendor_bill_id', '=', self.id)],
        }

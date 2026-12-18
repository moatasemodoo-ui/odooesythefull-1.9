from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

CATEGORIES = [
    ('bedroom', 'غرفة نوم'),
    ('door', 'أبواب خشب'),
    ('kitchen', 'مطبخ'),
    ('wardrobe', 'دولاب'),
    ('other', 'أخرى'),
]


class CarpentryOrder(models.Model):
    _name = 'carpentry.order'
    _description = 'طلب منجرة'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'delivery_date, id desc'

    name = fields.Char('الرقم', default='جديد', copy=False, readonly=True)
    partner_id = fields.Many2one('res.partner', 'العميل', required=True, tracking=True)
    phone = fields.Char(related='partner_id.phone', string='الهاتف', readonly=True)
    category = fields.Selection(CATEGORIES, 'نوع الطلب', default='bedroom', tracking=True)
    booking_date = fields.Date('تاريخ الحجز', default=fields.Date.context_today, tracking=True)
    production_start = fields.Date('بدء الإنتاج', tracking=True)
    delivery_date = fields.Date('تاريخ التسليم', tracking=True)
    suggested_start = fields.Date('البدء المقترح', compute='_compute_suggested_start')
    state = fields.Selection([
        ('draft', 'مسودة'),
        ('booked', 'محجوز'),
        ('confirmed', 'مؤكد'),
        ('in_production', 'قيد الإنتاج'),
        ('ready', 'جاهز للتسليم'),
        ('delivered', 'تم التسليم'),
        ('cancel', 'ملغي'),
    ], 'الحالة', default='draft', tracking=True, copy=False)
    line_ids = fields.One2many('carpentry.order.line', 'order_id', 'البنود', copy=True)
    material_ids = fields.One2many('carpentry.order.material', 'order_id', 'الخامات', copy=True)
    task_ids = fields.One2many('carpentry.task', 'order_id', 'خطة الإنتاج')
    payment_ids = fields.One2many('carpentry.payment', 'order_id', 'الدفعات')
    company_id = fields.Many2one('res.company', default=lambda s: s.env.company)
    currency_id = fields.Many2one(
        'res.currency', default=lambda s: s.env.company.currency_id)
    amount_total = fields.Monetary('الإجمالي', compute='_compute_amounts', store=True)
    amount_paid = fields.Monetary('المدفوع', compute='_compute_amounts', store=True)
    balance = fields.Monetary('المتبقي', compute='_compute_amounts', store=True)
    deposit_required = fields.Monetary('العربون المطلوب')
    # Owner addition (2026-11-30): the order carries its OWN journal —
    # «دفتر اليومية» — and every deposit/payment registered on the
    # order posts to it.  The default is the same resolution payments
    # used before this field existed (the workshop cash journal MNJ
    # via ensure_journal), so an untouched order behaves bit-for-bit
    # as before.  Changing the field never moves payments already
    # posted: they stay in the journal they were posted to.
    journal_id = fields.Many2one(
        'account.journal', 'دفتر اليومية',
        domain="[('company_id', '=', company_id), "
               "('type', 'in', ('cash', 'bank'))]",
        default=lambda self: self.env[
            'carpentry.workshop.setup'].ensure_journal(
            self.env.company).id,
        help='اليومية التي تُرحَّل إليها دفعات هذا الطلب: يومية '
             'المنجرة النقدية (الافتراضي)، محفظة المنجرة، أو أي '
             'يومية نقدية/بنكية للشركة (كالمحافظ الإلكترونية). '
             'تغييرها يؤثر في الدفعات الجديدة فقط ولا ينقل أي '
             'دفعة مُرحَّلة سابقاً.')
    material_cost = fields.Monetary('تكلفة الخامات', compute='_compute_costs')
    labor_cost = fields.Monetary('تكلفة العمالة', compute='_compute_costs')
    profit = fields.Monetary('الربح التقريبي', compute='_compute_costs')
    notes = fields.Text('ملاحظات')
    is_late = fields.Boolean('متأخر', compute='_compute_is_late', store=True)
    plan_end = fields.Date('نهاية الخطة', compute='_compute_is_late')
    has_conflict = fields.Boolean('تزاحم عمال', compute='_compute_has_conflict')
    sale_order_id = fields.Many2one('sale.order', 'طلب البيع', readonly=True, copy=False)
    current_stage_id = fields.Many2one('carpentry.stage', 'المرحلة الحالية',
                                       compute='_compute_current_stage')
    stock_move_ids = fields.One2many('stock.move', 'carpentry_order_id',
                                     'الحركات المخزنية', readonly=True)
    stock_move_count = fields.Integer('عدد الحركات المخزنية',
                                      compute='_compute_stock_move_count')
    stock_received = fields.Boolean('تم استلام المنتج في المخزون',
                                    copy=False, readonly=True)
    stock_delivered = fields.Boolean('تمت حركة التسليم', copy=False, readonly=True)

    @api.depends('line_ids.subtotal', 'payment_ids.amount')
    def _compute_amounts(self):
        for order in self:
            total = sum(order.line_ids.mapped('subtotal'))
            paid = sum(order.payment_ids.mapped('amount'))
            order.amount_total = total
            order.amount_paid = paid
            order.balance = total - paid

    @api.depends('line_ids.subtotal', 'material_ids.subtotal', 'task_ids.wage')
    def _compute_costs(self):
        for order in self:
            order.material_cost = sum(order.material_ids.mapped('subtotal'))
            order.labor_cost = sum(order.task_ids.mapped('wage'))
            order.profit = sum(order.line_ids.mapped('subtotal')) \
                - order.material_cost - order.labor_cost

    @api.depends('delivery_date')
    def _compute_suggested_start(self):
        cal = self.env['carpentry.calendar']
        rules = cal.get_rules()
        total = sum(max(d, 1) for d in
                    self.env['carpentry.stage'].search([]).mapped('duration_days'))
        for order in self:
            if order.delivery_date and total:
                order.suggested_start = cal.add_working_days(
                    order.delivery_date, total, -1, rules)
            else:
                order.suggested_start = False

    @api.depends('delivery_date', 'state', 'task_ids.date_end')
    def _compute_is_late(self):
        today = fields.Date.context_today(self)
        for order in self:
            ends = [d for d in order.task_ids.mapped('date_end') if d]
            order.plan_end = max(ends) if ends else False
            late = False
            if order.delivery_date and order.state not in ('delivered', 'cancel'):
                if order.delivery_date < today:
                    late = True
                elif order.plan_end and order.plan_end >= order.delivery_date:
                    late = True
            order.is_late = late

    @api.depends('task_ids.worker_id', 'task_ids.date_start',
                 'task_ids.date_end', 'task_ids.state')
    def _compute_has_conflict(self):
        for order in self:
            order.has_conflict = any(order.task_ids.mapped('conflict'))

    @api.depends('stock_move_ids')
    def _compute_stock_move_count(self):
        for order in self:
            order.stock_move_count = len(order.stock_move_ids)

    @api.depends('task_ids.state', 'task_ids.stage_id', 'task_ids.date_start')
    def _compute_current_stage(self):
        far = fields.Date.to_date('9999-12-31')
        for order in self:
            tasks = order.task_ids.sorted(
                key=lambda t: (t.stage_id.sequence or 0,
                               t.date_start or far, t.id))
            pending = tasks.filtered(lambda t: t.state != 'done')
            if pending:
                order.current_stage_id = pending[0].stage_id
            elif tasks:
                order.current_stage_id = tasks[-1].stage_id
            else:
                order.current_stage_id = False

    @api.constrains('booking_date', 'delivery_date')
    def _check_dates(self):
        for order in self:
            if order.booking_date and order.delivery_date \
                    and order.delivery_date < order.booking_date:
                raise ValidationError('تاريخ التسليم لا يمكن أن يسبق تاريخ الحجز.')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'جديد') == 'جديد':
                vals['name'] = self.env['ir.sequence'].next_by_code('carpentry.order') or 'جديد'
        return super().create(vals_list)

    # ----- الأزرار -----
    def action_book(self):
        for order in self:
            if not order.delivery_date:
                raise UserError('حدّد تاريخ التسليم قبل الحجز.')
        self.write({'state': 'booked'})

    def action_confirm(self):
        for order in self:
            if not order.delivery_date:
                raise UserError('حدّد تاريخ التسليم قبل التأكيد.')
            if not order.line_ids:
                raise UserError('أضف بنداً واحداً على الأقل.')
        self.write({'state': 'confirmed'})

    def action_start(self):
        for order in self:
            if not order.task_ids:
                order.action_generate_plan()
        self._consume_materials()
        self.write({'state': 'in_production'})
        self._consume_materials_stock()

    def action_ready(self):
        self.write({'state': 'ready'})
        self._receive_finished_stock()

    def action_deliver(self):
        self.write({'state': 'delivered'})
        self._deliver_finished_stock()

    def action_cancel(self):
        self.write({'state': 'cancel'})

    def action_draft(self):
        self.write({'state': 'draft'})

    def action_use_suggested_start(self):
        for order in self:
            if order.suggested_start:
                order.production_start = order.suggested_start

    def _consume_materials(self):
        Move = self.env['carpentry.material.move']
        for order in self:
            for line in order.material_ids.filtered(lambda l: not l.consumed and l.qty > 0):
                Move.create({
                    'material_id': line.material_id.id,
                    'move_type': 'out',
                    'qty': line.qty,
                    'order_id': order.id,
                    'note': 'استهلاك طلب %s' % order.name,
                })
                line.consumed = True

    # ----- حركات مخزون أودو (stock) -----
    def _stock_locations(self):
        """Workshop warehouse locations (owner rule 2026-11-27): all
        carpentry stock flows live inside the dedicated warehouse
        «مستودع المنجرة» — raw materials «الخامات» -> production
        «الإنتاج» -> finished-goods showroom «المعرض» -> customer.
        (Before this change the flows used the main warehouse's stock
        location and a module-level virtual production location;
        moves already posted there are history and stay untouched.)
        """
        company = self[:1].company_id or self.env.company
        _warehouse, raw, production, showroom = \
            self.env['carpentry.workshop.setup'].ensure_warehouse(company)
        customer = self.env.ref('stock.stock_location_customers',
                                raise_if_not_found=False) \
            or self.env['stock.location'].search([('usage', '=', 'customer')], limit=1)
        return raw, production, showroom, customer

    def _process_stock_move(self, product, qty, src, dst):
        self.ensure_one()
        move = self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': qty,
            'product_uom': product.uom_id.id,
            'location_id': src.id,
            'location_dest_id': dst.id,
            'carpentry_order_id': self.id,
            'origin': self.name,
        })
        move._action_confirm()
        # Force the done quantity: insufficient stock must never block the
        # workshop flow (the source quant may go negative). Odoo 19 only
        # validates picked moves, so flag the move picked first.
        move.quantity = qty
        move.picked = True
        move._action_done()
        return move

    def _consume_materials_stock(self):
        raw, production, _showroom, _customer = self._stock_locations()
        if not raw or not production:
            return
        for order in self:
            for line in order.material_ids:
                if line.consumed_stock or not line.product_id or line.qty <= 0:
                    continue
                order._process_stock_move(line.product_id, line.qty,
                                          raw, production)
                line.consumed_stock = True

    def _receive_finished_stock(self):
        _raw, production, showroom, _customer = self._stock_locations()
        if not production or not showroom:
            return
        for order in self:
            if order.stock_received:
                continue
            for line in order.line_ids:
                if line.product_id and line.qty > 0:
                    order._process_stock_move(line.product_id, line.qty,
                                              production, showroom)
            order.stock_received = True

    def _deliver_finished_stock(self):
        _raw, _production, showroom, customer = self._stock_locations()
        if not showroom or not customer:
            return
        for order in self:
            if order.stock_delivered:
                continue
            for line in order.line_ids:
                if line.product_id and line.qty > 0:
                    order._process_stock_move(line.product_id, line.qty,
                                              showroom, customer)
            order.stock_delivered = True

    def action_view_stock_moves(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'الحركات المخزنية',
            'res_model': 'stock.move',
            'view_mode': 'list,form',
            'domain': [('carpentry_order_id', '=', self.id)],
            'context': {'default_carpentry_order_id': self.id},
        }

    def action_generate_plan(self):
        """توليد مهام الإنتاج بالتتابع، مع تخطي العطل الأسبوعية والإجازات."""
        Task = self.env['carpentry.task']
        cal = self.env['carpentry.calendar']
        rules = cal.get_rules()
        stages = self.env['carpentry.stage'].search([])
        for order in self:
            if not order.production_start:
                raise UserError('حدّد تاريخ بدء الإنتاج أولاً (أو استخدم البدء المقترح).')
            order.task_ids.filtered(lambda t: t.state == 'todo').unlink()
            kept = order.task_ids
            done_stage_ids = kept.mapped('stage_id').ids
            current = cal.next_working(order.production_start, 1, rules)
            kept_ends = [d for d in kept.mapped('date_end') if d]
            if kept_ends:
                nxt = cal.add_working_days(max(kept_ends), 1, 1, rules)
                current = max(current, nxt)
            vals = []
            for stage in stages:
                if stage.id in done_stage_ids:
                    continue
                end = cal.add_working_days(current, max(stage.duration_days, 1) - 1, 1, rules)
                vals.append({
                    'order_id': order.id,
                    'stage_id': stage.id,
                    'date_start': current,
                    'date_end': end,
                })
                current = cal.add_working_days(end, 1, 1, rules)
            Task.create(vals)


class CarpentryOrderLine(models.Model):
    _name = 'carpentry.order.line'
    _description = 'بند طلب منجرة'

    order_id = fields.Many2one('carpentry.order', required=True, ondelete='cascade')
    product_id = fields.Many2one('product.product', 'المنتج')
    product_type = fields.Selection(CATEGORIES, 'النوع', default='bedroom')
    name = fields.Char('الوصف', required=True)
    width = fields.Float('العرض (سم)')
    height = fields.Float('الارتفاع (سم)')
    thickness = fields.Float('السماكة (سم)')
    wood_type = fields.Char('الخامة / نوع الخشب')
    color = fields.Char('اللون')
    qty = fields.Float('الكمية', default=1.0)
    unit_price = fields.Float('سعر الوحدة')
    subtotal = fields.Float('المجموع', compute='_compute_subtotal', store=True)

    @api.depends('qty', 'unit_price')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.unit_price

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for line in self:
            if line.product_id:
                line.name = line.product_id.display_name
                line.unit_price = line.product_id.list_price
                category = line.product_id.product_tmpl_id.carpentry_category
                if category:
                    line.product_type = category


class CarpentryPayment(models.Model):
    _name = 'carpentry.payment'
    _description = 'دفعة'
    _order = 'date desc, id desc'

    order_id = fields.Many2one('carpentry.order', required=True, ondelete='cascade')
    date = fields.Date('التاريخ', default=fields.Date.context_today, required=True)
    amount = fields.Float('المبلغ', required=True)
    method = fields.Selection([
        ('cash', 'نقداً'),
        ('transfer', 'حوالة'),
        ('other', 'أخرى'),
    ], 'الطريقة', default='cash')
    note = fields.Char('ملاحظة')
    # Owner rule (2026-11-27): every workshop payment is ALSO a real
    # posted accounting payment.  Owner addition (same day): the
    # payment lands in the workshop journal the user picks —
    # «يومية المنجرة» (cash, the default) or «محفظة المنجرة»
    # (e-wallet) — e.g. a customer paying by wallet transfer.
    journal_id = fields.Many2one(
        'account.journal', 'اليومية / المحفظة',
        domain="[('type', 'in', ('cash', 'bank'))]",
        help='اليومية التي تُرحَّل إليها هذه الدفعة محاسبياً. '
             'الافتراضي: يومية المنجرة (نقداً).')
    account_payment_id = fields.Many2one(
        'account.payment', 'الدفعة المحاسبية', readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        # The order is the source of truth for the journal: a payment
        # created without an explicit journal inherits its order's
        # «دفتر اليومية» (which itself defaults to the workshop cash
        # journal MNJ).  An explicit per-payment journal still wins
        # for that line, exactly as before.
        Order = self.env['carpentry.order']
        for vals in vals_list:
            if not vals.get('journal_id') and vals.get('order_id'):
                order = Order.browse(vals['order_id'])
                if order.journal_id:
                    vals['journal_id'] = order.journal_id.id
        payments = super().create(vals_list)
        payments._register_account_payments()
        return payments

    def _register_account_payments(self):
        setup = self.env['carpentry.workshop.setup']
        for payment in self:
            if payment.account_payment_id or payment.amount <= 0:
                continue
            order = payment.order_id
            company = order.company_id or self.env.company
            journal = payment.journal_id or setup.ensure_journal(company)
            if not payment.journal_id:
                payment.journal_id = journal
            acc_payment = self.env['account.payment'].create({
                'payment_type': 'inbound',
                'partner_type': 'customer',
                'partner_id': order.partner_id.id,
                'amount': payment.amount,
                'currency_id': (order.currency_id or company.currency_id).id,
                'journal_id': journal.id,
                'date': payment.date,
                'memo': order.name,
                'company_id': company.id,
            })
            acc_payment.action_post()
            payment.account_payment_id = acc_payment.id

    def write(self, vals):
        # A posted accounting payment must never silently desync from
        # its workshop payment: block amount/date/journal edits
        # while linked.
        if 'journal_id' in vals:
            for payment in self:
                acc = payment.account_payment_id
                if acc and acc.state not in ('draft', 'canceled') \
                        and vals['journal_id'] != acc.journal_id.id:
                    raise UserError(
                        'هذه الدفعة مسجّلة محاسبياً في «%s» ولا يمكن '
                        'نقلها ليومية أخرى مباشرة. احذف الدفعة '
                        '(سيُلغى قيدها المحاسبي) ثم أضف دفعة جديدة '
                        'باليومية الصحيحة.'
                        % (acc.journal_id.name or 'يومية المنجرة'))
        if vals.keys() & {'amount', 'date'}:
            for payment in self:
                acc = payment.account_payment_id
                if acc and acc.state not in ('draft', 'canceled'):
                    raise UserError(
                        'هذه الدفعة مسجّلة محاسبياً في «%s» '
                        'ولا يمكن تعديل مبلغها أو تاريخها مباشرة. '
                        'احذف الدفعة (سيُلغى قيدها المحاسبي) ثم أضف '
                        'دفعة جديدة بالمبلغ الصحيح.'
                        % (acc.journal_id.name or 'يومية المنجرة'))
        return super().write(vals)

    def unlink(self):
        for payment in self:
            acc = payment.account_payment_id
            if not acc:
                continue
            try:
                if acc.state not in ('draft', 'canceled'):
                    acc.action_cancel()
                acc.unlink()
            except UserError:
                raise
            except Exception:
                raise UserError(
                    'تعذّر حذف الدفعة المحاسبية المرتبطة من «%s». '
                    'ألغِ الدفعة أولاً من المحاسبة '
                    '(المدفوعات) ثم احذف دفعة المنجرة.'
                    % (acc.journal_id.name or 'يومية المنجرة'))
        return super().unlink()

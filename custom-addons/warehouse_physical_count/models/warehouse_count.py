from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools.float_utils import float_compare


class WarehousePhysicalCountTeam(models.Model):
    """Reusable count team — transferred from stock_inventory_count_pro
    (models/inventory_count.py: StockInventoryTeam). Same fields, renamed
    model to the warehouse.physical.count.* namespace."""
    _name = 'warehouse.physical.count.team'
    _description = 'Warehouse Physical Count Team'
    _order = 'name'

    name = fields.Char(string='اسم الفريق', required=True)
    leader_id = fields.Many2one('res.users', string='رئيس الفريق', default=lambda self: self.env.user)
    member_ids = fields.Many2many('res.users', string='أعضاء الفريق')
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company, required=True)


class WarehousePhysicalCount(models.Model):
    _name = 'warehouse.physical.count'
    _description = 'Warehouse Physical Count'
    _order = 'count_date desc, id desc'

    name = fields.Char(string='رقم الجرد', required=True, copy=False, default='جديد', readonly=True)
    warehouse_id = fields.Many2one('stock.warehouse', string='المستودع', required=True)
    # Explicit company (transferred from stock_inventory_count_pro:
    # company_id, required, default env.company). WPC previously derived
    # the company only from warehouse_id.company_id; the explicit field
    # makes multi-company filtering/record rules possible and is kept in
    # sync with the warehouse by _onchange_warehouse_id below.
    company_id = fields.Many2one('res.company', string='الشركة', required=True,
                                 default=lambda self: self.env.company)
    team_id = fields.Many2one(
        'warehouse.physical.count.team', string='فريق الجرد',
        domain="[('company_id', '=', company_id)]",
    )
    team_user_ids = fields.Many2many(
        'res.users', 'warehouse_count_user_rel', 'count_id', 'user_id',
        string='أعضاء فريق الجرد'
    )
    count_date = fields.Date(string='تاريخ الجرد', required=True, default=fields.Date.context_today)
    product_load_mode = fields.Selection(
        [('auto', 'تلقائي'), ('manual', 'يدوي')],
        string='طريقة إضافة المنتجات', required=True, default='auto'
    )
    line_ids = fields.One2many('warehouse.physical.count.line', 'count_id', string='بنود الجرد')
    state = fields.Selection(
        [('draft', 'مسودة'), ('counted', 'جاهز للاعتماد'), ('approved', 'معتمد'),
         ('cancel', 'ملغي')],
        string='الحالة', default='draft', required=True, copy=False
    )
    approved_by = fields.Many2one('res.users', string='اعتمد بواسطة', readonly=True, copy=False)
    approved_at = fields.Datetime(string='تاريخ الاعتماد', readonly=True, copy=False)
    # Transferred from stock_inventory_count_pro: free-text note + computed
    # line count shown on the form/list.
    note = fields.Text(string='البيان')
    line_count = fields.Integer(compute='_compute_line_count', string='عدد المنتجات')

    @api.depends('line_ids')
    def _compute_line_count(self):
        for record in self:
            record.line_count = len(record.line_ids)

    @api.onchange('warehouse_id')
    def _onchange_warehouse_id(self):
        if self.warehouse_id and self.warehouse_id.company_id:
            self.company_id = self.warehouse_id.company_id

    @api.onchange('team_id')
    def _onchange_team_id(self):
        # Reusable team (SICP) fills the ad-hoc member list (WPC); the
        # ad-hoc list stays editable so existing counts keep working.
        if self.team_id:
            self.team_user_ids = [(6, 0, self.team_id.member_ids.ids)]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'جديد') == 'جديد':
                vals['name'] = self.env['ir.sequence'].next_by_code('warehouse.physical.count') or 'جديد'
        return super().create(vals_list)

    def write(self, vals):
        for rec in self:
            if rec.state in ('approved', 'cancel') and any(k in vals for k in ('warehouse_id', 'company_id', 'team_id', 'team_user_ids', 'count_date', 'product_load_mode', 'line_ids')):
                raise UserError(_('لا يمكن تعديل كشف جرد معتمد أو ملغي.'))
        return super().write(vals)

    def unlink(self):
        if any(rec.state == 'approved' for rec in self):
            raise UserError(_('لا يمكن حذف كشف جرد معتمد.'))
        return super().unlink()

    def _get_warehouse_locations(self):
        self.ensure_one()
        root = self.warehouse_id.lot_stock_id
        if not root:
            raise UserError(_('لم يتم إعداد موقع المخزون الرئيسي لهذا المستودع.'))
        return self.env['stock.location'].search([
            ('id', 'child_of', root.id),
            ('usage', '=', 'internal'),
            ('company_id', 'in', [False, self.warehouse_id.company_id.id]),
        ])

    def action_load_products(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('يمكن تحميل المنتجات في حالة المسودة فقط.'))
            if not rec.warehouse_id:
                raise UserError(_('يرجى اختيار المستودع أولاً.'))
            if rec.product_load_mode != 'auto':
                raise UserError(_('اختر الوضع التلقائي لتحميل الأصناف، أو أضف الأصناف يدوياً من جدول البنود.'))
            if rec.line_ids:
                raise UserError(_('توجد منتجات مضافة بالفعل. احذف البنود الحالية قبل إعادة التحميل.'))
            locations = rec._get_warehouse_locations()
            quants = self.env['stock.quant'].search([
                ('location_id', 'in', locations.ids),
                ('quantity', '!=', 0),
                ('product_id.is_storable', '=', True),
            ])
            products = quants.mapped('product_id').filtered(lambda p: p.active).sorted('display_name')
            if not products:
                raise UserError(_('لا توجد أصناف لها رصيد في المواقع الداخلية لهذا المستودع.'))
            # Theoretical qty per product (transferred from
            # stock_inventory_count_pro._fill_automatic_lines): sum of the
            # warehouse quants, shown next to the counted qty so the
            # difference is visible before approval.
            theoretical = {}
            for quant in quants:
                theoretical[quant.product_id.id] = theoretical.get(quant.product_id.id, 0.0) + quant.quantity
            rec.line_ids = [(0, 0, {
                'product_id': product.id,
                'theoretical_qty': theoretical.get(product.id, 0.0),
                'actual_qty': theoretical.get(product.id, 0.0),
            }) for product in products]
        return True

    def action_mark_counted(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('هذا الكشف ليس في حالة المسودة.'))
            if not rec.warehouse_id:
                raise UserError(_('يرجى اختيار المستودع.'))
            if not rec.line_ids:
                raise UserError(_('أضف المنتجات قبل إنهاء الجرد.'))
            if any(line.actual_qty < 0 for line in rec.line_ids):
                raise UserError(_('لا يمكن إدخال كمية فعلية سالبة.'))
            rec.state = 'counted'
        return True

    def _apply_product_count(self, line, locations):
        """Apply one total warehouse count while retaining each existing internal bin.

        Shortages are deducted from existing positive quants across the warehouse locations.
        Surpluses are added to the warehouse's main stock location.
        """
        Quant = self.env['stock.quant'].with_company(self.warehouse_id.company_id)
        product = line.product_id
        quants = Quant.search([
            ('product_id', '=', product.id),
            ('location_id', 'in', locations.ids),
            ('company_id', '=', self.warehouse_id.company_id.id),
        ])
        system_qty = sum(quants.mapped('quantity'))
        rounding = product.uom_id.rounding
        difference = line.actual_qty - system_qty
        if float_compare(difference, 0.0, precision_rounding=rounding) == 0:
            return Quant.browse()

        to_apply = Quant.browse()
        inventory_context = {'inventory_mode': True, 'allowed_company_ids': [self.warehouse_id.company_id.id]}
        if difference < 0:
            shortage = -difference
            # Consume the shortage from the warehouse's current positive quant balances.
            for quant in quants.sorted(lambda q: (q.location_id.complete_name, q.id)):
                if float_compare(shortage, 0.0, precision_rounding=rounding) <= 0:
                    break
                available = max(quant.quantity, 0.0)
                if float_compare(available, 0.0, precision_rounding=rounding) <= 0:
                    continue
                reduction = min(available, shortage)
                new_count = quant.quantity - reduction
                quant.with_context(**inventory_context).write({'inventory_quantity': new_count})
                to_apply |= quant
                shortage -= reduction
            if float_compare(shortage, 0.0, precision_rounding=rounding) > 0:
                raise UserError(_('تعذر معالجة العجز للصنف %s بسبب عدم كفاية أرصدة المواقع الداخلية.') % product.display_name)
        else:
            main_location = self.warehouse_id.lot_stock_id
            target_quant = quants.filtered(lambda q: q.location_id == main_location)[:1]
            if target_quant:
                target_quant.with_context(**inventory_context).write({'inventory_quantity': target_quant.quantity + difference})
            else:
                target_quant = Quant.with_context(**inventory_context).create({
                    'product_id': product.id,
                    'location_id': main_location.id,
                    # company_id (transferred from the archived
                    # warehouse_physical_count_backup fix): a new surplus
                    # quant must belong to the warehouse's company, not to
                    # whichever company the current user/env is on — the
                    # search above already filters by this company, and the
                    # create must match it (multi-company safety).
                    'company_id': self.warehouse_id.company_id.id,
                    'inventory_quantity': difference,
                })
            to_apply |= target_quant
        return to_apply

    def action_approve(self):
        for rec in self:
            # Manager-only approval (transferred from
            # stock_inventory_count_pro.action_apply).
            if not self.env.user.has_group('stock.group_stock_manager'):
                raise UserError(_('اعتماد الجرد متاح لمدير المخزون فقط.'))
            if rec.state != 'counted':
                raise UserError(_('يجب إنهاء إدخال الكميات أولاً.'))
            if not rec.line_ids:
                raise UserError(_('لا توجد بنود لاعتمادها.'))
            if len(rec.line_ids.mapped('product_id')) != len(rec.line_ids):
                raise ValidationError(_('يوجد صنف مكرر في كشف الجرد.'))
            locations = rec._get_warehouse_locations()
            quants_to_apply = self.env['stock.quant']
            for line in rec.line_ids:
                quants_to_apply |= rec._apply_product_count(line, locations)
                # applied_qty is updated by the line write-guard exception
                # below (applied_qty-only writes are allowed in 'counted').
                line.applied_qty = line.actual_qty
            if quants_to_apply:
                quants_to_apply.with_context(
                    inventory_mode=True,
                    allowed_company_ids=[rec.warehouse_id.company_id.id],
                ).action_apply_inventory()
            rec.write({
                'state': 'approved',
                'approved_by': self.env.user.id,
                'approved_at': fields.Datetime.now(),
            })
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('تم اعتماد الجرد'),
                'message': _('تم تطبيق الكميات الفعلية على مخزون المستودع من خلال تسوية المخزون في Odoo.'),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_reset_draft(self):
        for rec in self:
            if rec.state == 'approved':
                raise UserError(_('لا يمكن إعادة كشف معتمد إلى المسودة. أنشئ كشف جرد جديداً عند الحاجة.'))
            rec.state = 'draft'

    # Transferred from stock_inventory_count_pro (action_cancel /
    # action_print_report): cancel a draft/counted count, and print the
    # QWeb count report (views/warehouse_count_report_*.xml).
    def action_cancel(self):
        for rec in self:
            if rec.state == 'approved':
                raise UserError(_('لا يمكن إلغاء كشف جرد معتمد.'))
            rec.state = 'cancel'
        return True

    def action_print_report(self):
        self.ensure_one()
        return self.env.ref(
            'warehouse_physical_count.action_warehouse_physical_count_report'
        ).report_action(self)


class WarehousePhysicalCountLine(models.Model):
    _name = 'warehouse.physical.count.line'
    _description = 'Warehouse Physical Count Line'
    _order = 'id'

    count_id = fields.Many2one('warehouse.physical.count', required=True, ondelete='cascade')
    product_id = fields.Many2one(
        'product.product', string='اسم المنتج', required=True,
        domain=[('is_storable', '=', True)],
    )
    # Transferred from stock_inventory_count_pro.line: display UoM, system
    # (theoretical) qty, stored difference, approved qty, per-line note.
    uom_id = fields.Many2one('uom.uom', string='وحدة القياس', related='product_id.uom_id', readonly=True)
    theoretical_qty = fields.Float(string='الكمية الدفترية', digits='Product Unit of Measure')
    actual_qty = fields.Float(
        string='الكمية الفعلية', digits='Product Unit of Measure',
        default=0.0, required=True,
    )
    difference_qty = fields.Float(string='الفرق', compute='_compute_difference', store=True,
                                  digits='Product Unit of Measure')
    applied_qty = fields.Float(string='الكمية المعتمدة', digits='Product Unit of Measure', readonly=True)
    note = fields.Char(string='ملاحظة')

    @api.depends('theoretical_qty', 'actual_qty')
    def _compute_difference(self):
        for line in self:
            line.difference_qty = line.actual_qty - line.theoretical_qty

    @api.onchange('product_id')
    def _onchange_product_id(self):
        # Transferred from stock_inventory_count_pro.line
        # _onchange_product_id: prefill the system qty and default the
        # counted qty to it, so the user only corrects differences.
        if self.product_id and self.count_id.warehouse_id:
            locations = self.count_id._get_warehouse_locations()
            quants = self.env['stock.quant'].search([
                ('product_id', '=', self.product_id.id),
                ('location_id', 'in', locations.ids),
                ('company_id', '=', self.count_id.warehouse_id.company_id.id),
            ])
            self.theoretical_qty = sum(quants.mapped('quantity'))
            self.actual_qty = self.theoretical_qty

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            count = self.env['warehouse.physical.count'].browse(vals.get('count_id'))
            if count and count.state != 'draft':
                raise UserError(_('لا يمكن إضافة منتجات بعد إنهاء إدخال الكميات.'))
        return super().create(vals_list)

    def write(self, vals):
        # Approval itself stamps applied_qty on counted lines (see
        # action_approve); that internal write is the only non-draft
        # line write allowed.
        if set(vals) <= {'applied_qty'} and all(
            line.count_id.state == 'counted' for line in self
        ):
            return super().write(vals)
        if any(line.count_id.state != 'draft' for line in self):
            raise UserError(_('لا يمكن تعديل بنود الجرد بعد إنهاء إدخال الكميات.'))
        return super().write(vals)

    def unlink(self):
        if any(line.count_id.state != 'draft' for line in self):
            raise UserError(_('لا يمكن حذف بنود الجرد بعد إنهاء إدخال الكميات.'))
        return super().unlink()

    @api.constrains('product_id', 'count_id')
    def _check_product_unique(self):
        for line in self:
            duplicate = self.search_count([
                ('id', '!=', line.id),
                ('count_id', '=', line.count_id.id),
                ('product_id', '=', line.product_id.id),
            ])
            if duplicate:
                raise ValidationError(_('لا يمكن تكرار المنتج في كشف الجرد نفسه.'))

    # Transferred from stock_inventory_count_pro.line._check_actual_qty:
    # reject a negative counted qty at the line itself, not only when
    # marking the count as counted.
    @api.constrains('actual_qty')
    def _check_actual_qty(self):
        for line in self:
            if line.actual_qty < 0:
                raise ValidationError(_('لا يمكن أن تكون الكمية الفعلية سالبة.'))

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools import float_round

from ..models.additional_cost import (
    CORE_SPLIT_METHOD, COST_TYPES, SPLIT_METHODS, TYPE_PRODUCT_CODE,
    default_expense_account, product_for_type, service_bill_cost_line_vals)


class EsyPurchaseAdditionalCostWizard(models.TransientModel):
    _name = 'esy.purchase.additional.cost.wizard'
    _description = 'معالج إضافة التكاليف الإضافية للمشتريات'

    operation_id = fields.Many2one(
        'esy.purchase.additional.cost', 'عملية التكاليف الإضافية',
        readonly=True, copy=False,
        help='العملية المسودة التي يُحفظ فيها عمل هذا المعالج عند المعاينة '
             'أو الحفظ كمسودة، لتظهر بكامل تفاصيلها عند فتح الفاتورة مجدداً.')
    purchase_order_id = fields.Many2one(
        'purchase.order', 'أمر الشراء', required=True, readonly=True)
    vendor_bill_id = fields.Many2one(
        'account.move', 'فاتورة المورد', required=True,
        domain="[('move_type', '=', 'in_invoice'), ('state', '!=', 'cancel')]")
    service_bill_ids = fields.Many2many(
        'account.move', 'esy_additional_cost_wizard_service_bill_rel',
        'wizard_id', 'bill_id', string='فواتير الخدمات',
        domain="[('move_type', 'in', ('in_invoice', 'in_refund')),"
               " ('state', 'in', ('draft', 'posted')),"
               " ('company_id', '=', company_id),"
               " ('id', '!=', vendor_bill_id)]",
        help='فواتير الخدمات (شحن، جمارك، تأمين...) التي تُحمَّل على منتجات أمر '
             'الشراء. يمكن تحديد أكثر من فاتورة، ثم إنشاء بنود التكلفة منها '
             'تلقائياً. إزالة فاتورة من التحديد لا تحذف البنود التي أُنشئت '
             'منها؛ تبقى البنود قابلة للتعديل والحذف يدوياً.')
    picking_ids = fields.Many2many('stock.picking', string='الاستلامات المخزنية')
    apply_scope = fields.Selection(
        [('all', 'كامل أمر الشراء'), ('selected', 'أصناف محددة')],
        string='نطاق التحميل', default='all', required=True)
    selected_purchase_line_ids = fields.Many2many(
        'purchase.order.line', string='الأصناف المحددة',
        domain="[('order_id', '=', purchase_order_id)]")
    currency_id = fields.Many2one(
        'res.currency', 'عملة التكاليف', required=True,
        default=lambda self: self.env.company.currency_id)
    company_currency_id = fields.Many2one(
        'res.currency', 'عملة الشركة', related='company_id.currency_id', readonly=True)
    company_id = fields.Many2one(
        'res.company', 'الشركة', related='purchase_order_id.company_id', readonly=True)
    tax_mode = fields.Selection(
        [('untaxed', 'بدون الضريبة القابلة للاسترداد'),
         ('total', 'شامل الضريبة')],
        string='معالجة الضريبة', default='untaxed', required=True)
    allow_duplicate = fields.Boolean(
        'السماح بعملية مطابقة سابقة',
        help='لا تفعّله إلا إذا كانت هذه تكلفة جديدة فعلاً بنفس القيم، لا إعادة تحميل للتكلفة نفسها.')
    cost_line_ids = fields.One2many(
        'esy.purchase.additional.cost.wizard.line', 'wizard_id', 'بنود التكلفة')
    preview_line_ids = fields.One2many(
        'esy.purchase.additional.cost.wizard.preview', 'wizard_id', 'معاينة التوزيع')
    amount_total_currency = fields.Monetary(
        'إجمالي التكاليف', currency_field='currency_id',
        compute='_compute_amounts')
    amount_total = fields.Monetary(
        'الإجمالي بعملة الشركة', currency_field='company_currency_id',
        compute='_compute_amounts')

    @api.depends('cost_line_ids.amount_currency', 'cost_line_ids.amount_company')
    def _compute_amounts(self):
        for wizard in self:
            wizard.amount_total_currency = sum(
                wizard.cost_line_ids.mapped('amount_currency'))
            wizard.amount_total = sum(wizard.cost_line_ids.mapped('amount_company'))

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        operation = self.env['esy.purchase.additional.cost'].browse(
            values.get('operation_id')
            or self.env.context.get('default_operation_id'))
        if operation and not values.get('cost_line_ids'):
            # Resuming a saved draft: show its lines with amounts, not the
            # fresh zero-amount presets.
            values['cost_line_ids'] = [(0, 0, {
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
            }) for line in operation.cost_line_ids]
        order = self.env['purchase.order'].browse(
            values.get('purchase_order_id') or self.env.context.get('default_purchase_order_id'))
        if order:
            bills = order.invoice_ids.filtered(
                lambda move: move.move_type == 'in_invoice' and move.state != 'cancel')
            pickings = order.picking_ids.filtered(
                lambda picking: picking.state == 'done'
                and picking.picking_type_id.code == 'incoming')
            values.setdefault('purchase_order_id', order.id)
            if bills:
                values.setdefault('vendor_bill_id', bills.sorted('id')[-1].id)
            values.setdefault('picking_ids', [(6, 0, pickings.ids)])
            values.setdefault('currency_id', order.currency_id.id)
            values.setdefault('selected_purchase_line_ids', [(6, 0, order.order_line.ids)])
            if not values.get('cost_line_ids'):
                defaults = []
                for cost_type, label, method in (
                        ('shipping', 'مصاريف الشحن والنقل', 'quantity'),
                        ('customs', 'الجمارك والتخليص', 'value'),
                        ('insurance', 'التأمين', 'equal')):
                    product = self._product_for_type(cost_type)
                    account = self._default_expense_account(order.company_id)
                    defaults.append((0, 0, {
                        'cost_type': cost_type,
                        'name': label,
                        'product_id': product.id if product else False,
                        'account_id': account.id if account else False,
                        'split_method': method,
                        'amount_currency': 0.0,
                    }))
                values['cost_line_ids'] = defaults
        return values

    @api.model
    def _product_for_type(self, cost_type):
        return product_for_type(self.env, cost_type)

    @api.model
    def _default_expense_account(self, company):
        return default_expense_account(self.env, company)

    def action_import_service_bills(self):
        self.ensure_one()
        if not self.service_bill_ids:
            raise UserError(_('حدد فاتورة خدمات واحدة على الأقل أولاً.'))
        existing = set(self.cost_line_ids.mapped('source_move_line_id').ids)
        vals_list, skipped = service_bill_cost_line_vals(
            self.env, self.service_bill_ids, self.tax_mode,
            self.currency_id, self.company_id, existing)
        # Drop untouched zero-amount placeholder lines so imported lines are
        # not blocked by the amount validation.
        placeholders = self.cost_line_ids.filtered(
            lambda line: not line.amount_currency and not line.source_move_line_id)
        if vals_list and placeholders:
            placeholders.unlink()
        created = self.env['esy.purchase.additional.cost.wizard.line']
        for vals in vals_list:
            created |= created.create(dict(vals, wizard_id=self.id))
        if self.operation_id:
            # Keep the saved draft in step with the imported lines.
            self._sync_operation(state=self.operation_id.state)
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
                    'name': _('إضافة التكاليف الإضافية'),
                    'res_model': self._name,
                    'res_id': self.id,
                    'view_mode': 'form',
                    'target': 'new',
                },
            },
        }

    def _conversion_date(self):
        self.ensure_one()
        return self.vendor_bill_id.invoice_date or self.vendor_bill_id.date or fields.Date.context_today(self)

    def _convert(self, amount, from_currency):
        self.ensure_one()
        if not amount or from_currency == self.company_currency_id:
            return amount
        return from_currency._convert(
            amount, self.company_currency_id, self.company_id, self._conversion_date())

    def _target_purchase_lines(self):
        self.ensure_one()
        lines = self.purchase_order_id.order_line.filtered(
            lambda line: not line.display_type and line.product_id)
        if self.apply_scope == 'selected':
            lines &= self.selected_purchase_line_ids
        return lines

    def _line_values(self, line):
        self.ensure_one()
        product = line.product_id
        qty = line.product_uom_id._compute_quantity(line.qty_received, product.uom_id)
        unit_price = self._convert(line.price_unit, line.currency_id or self.purchase_order_id.currency_id)
        # PO price is per PO UoM; normalize it to the product UoM.
        if line.product_uom_id != product.uom_id and line.product_uom_id.factor:
            unit_price = unit_price * product.uom_id.factor / line.product_uom_id.factor
        return {
            'purchase_line': line,
            'product': product,
            'quantity': qty,
            'unit_price': unit_price,
            'line_total': qty * unit_price,
            'weight': qty * (product.weight or 0.0),
            'volume': qty * (product.volume or 0.0),
        }

    def _validate_inputs(self, require_amounts=True):
        self.ensure_one()
        order = self.purchase_order_id
        if order.state not in ('purchase', 'done'):
            raise UserError(_('اعتمد أمر الشراء أولاً.'))
        if not self.vendor_bill_id:
            raise UserError(_('أنشئ فاتورة المورد أولاً، ثم أضف التكاليف الإضافية.'))
        if not self.picking_ids:
            raise UserError(_('لا يوجد استلام مخزني منجز مرتبط بأمر الشراء.'))
        lines = self._target_purchase_lines()
        if not lines:
            raise UserError(_('حدد صنفاً واحداً على الأقل لتحميل التكاليف عليه.'))
        for line in lines:
            if line.qty_received <= 0:
                raise UserError(_('الصنف %s لم يُستلم بعد.') % line.product_id.display_name)
            if line.product_id.cost_method not in ('fifo', 'average'):
                raise UserError(_(
                    'الصنف %(product)s بطريقة تقييم لا تدعم التكاليف الإضافية. '
                    'غيّر طريقة تكلفة فئته إلى متوسط التكلفة AVCO أو FIFO أولاً.',
                    product=line.product_id.display_name))
            moves = line.move_ids.filtered(
                lambda move: move.state == 'done' and move.picking_id in self.picking_ids)
            if not moves:
                raise UserError(_(
                    'لا توجد حركة استلام منجزة للصنف %s داخل الاستلامات المحددة.')
                    % line.product_id.display_name)
        if require_amounts:
            if not self.cost_line_ids:
                raise UserError(_('أضف بند تكلفة واحداً على الأقل.'))
            for cost_line in self.cost_line_ids:
                if not cost_line.amount_currency:
                    raise UserError(_('مبلغ بند التكلفة «%s» لا يمكن أن يكون صفراً.')
                                    % cost_line.name)
                if not cost_line.product_id or not cost_line.account_id:
                    raise UserError(_('حدد منتج الخدمة وحساب التكلفة لبند «%s».')
                                    % cost_line.name)
        return lines

    def _compute_distribution(self):
        self.ensure_one()
        purchase_lines = self._validate_inputs()
        values = [self._line_values(line) for line in purchase_lines]
        rounding = self.company_currency_id.rounding or 0.01
        shares = {line.id: {} for line in purchase_lines}
        for cost_line in self.cost_line_ids:
            amount_company = self._convert(cost_line.amount_currency, self.currency_id)
            cost_line.amount_company = amount_company
            bases = []
            for value in values:
                if cost_line.split_method == 'quantity':
                    base = value['quantity']
                elif cost_line.split_method == 'value':
                    base = value['line_total']
                elif cost_line.split_method == 'weight':
                    base = value['weight']
                elif cost_line.split_method == 'volume':
                    base = value['volume']
                else:
                    base = 1.0
                bases.append(base)
            total_base = sum(bases)
            if not total_base:
                labels = dict(SPLIT_METHODS)
                raise UserError(_(
                    'لا يمكن التوزيع %(method)s لبند «%(name)s» لأن مجموع الأساس صفر. '
                    'أدخل الوزن أو الحجم للمنتجات أو اختر طريقة أخرى.',
                    method=labels[cost_line.split_method], name=cost_line.name))
            raw_shares = [amount_company * base / total_base for base in bases]
            rounded = [
                float_round(share, precision_rounding=rounding, rounding_method='HALF-UP')
                for share in raw_shares]
            difference = self.company_currency_id.round(amount_company - sum(rounded))
            if difference:
                index = len(rounded) - 1
                rounded[index] = self.company_currency_id.round(rounded[index] + difference)
            for value, share in zip(values, rounded):
                shares[value['purchase_line'].id][cost_line.id] = share
        for value in values:
            line_shares = shares[value['purchase_line'].id]
            value['shares'] = line_shares
            value['total_loaded'] = sum(line_shares.values())
            value['additional_unit_cost'] = (
                value['total_loaded'] / value['quantity'] if value['quantity'] else 0.0)
            value['final_unit_cost'] = value['unit_price'] + value['additional_unit_cost']
        return values

    def _preview_values(self, values):
        cost_type_by_id = {line.id: line.cost_type for line in self.cost_line_ids}
        preview = []
        for value in values:
            by_type = {cost_type: 0.0 for cost_type, _label in COST_TYPES}
            for cost_line_id, amount in value['shares'].items():
                by_type[cost_type_by_id[cost_line_id]] += amount
            preview.append((0, 0, {
                'purchase_line_id': value['purchase_line'].id,
                'product_id': value['product'].id,
                'quantity': value['quantity'],
                'unit_price': value['unit_price'],
                'line_total': value['line_total'],
                'shipping_share': by_type['shipping'],
                'customs_share': by_type['customs'],
                'insurance_share': by_type['insurance'],
                'handling_share': by_type['handling'],
                'other_share': by_type['other'],
                'total_loaded': value['total_loaded'],
                'additional_unit_cost': value['additional_unit_cost'],
                'final_unit_cost': value['final_unit_cost'],
            }))
        return preview

    def _sync_operation(self, values=None, state='preview'):
        """Persist this wizard into its draft operation (creating it on
        first save) so reopening the bill shows the full details, amounts
        and products. Returns (operation, {wizard line id: operation line})."""
        self.ensure_one()
        Operation = self.env['esy.purchase.additional.cost']
        operation = self.operation_id
        if operation and operation.state not in ('draft', 'preview'):
            raise UserError(_('لا يمكن تعديل عملية منفذة أو ملغاة.'))
        vals = {
            'purchase_order_id': self.purchase_order_id.id,
            'vendor_bill_id': self.vendor_bill_id.id,
            'service_bill_ids': [(6, 0, self.service_bill_ids.ids)],
            'picking_ids': [(6, 0, self.picking_ids.ids)],
            'selected_purchase_line_ids': [
                (6, 0, self._target_purchase_lines().ids)],
            'apply_scope': self.apply_scope,
            'currency_id': self.currency_id.id,
            'company_id': self.company_id.id,
            'tax_mode': self.tax_mode,
            'state': state,
        }
        if operation:
            operation.write(vals)
        else:
            operation = Operation.create(
                dict(vals, date=fields.Date.context_today(self)))
            self.operation_id = operation
        # Results first: their shares reference the cost lines.
        operation.result_line_ids.unlink()
        operation.cost_line_ids.unlink()
        operation_lines = {}
        for cost_line in self.cost_line_ids:
            operation_lines[cost_line.id] = self.env[
                'esy.purchase.additional.cost.line'].create({
                    'operation_id': operation.id,
                    'sequence': cost_line.sequence,
                    'cost_type': cost_line.cost_type,
                    'name': cost_line.name,
                    'product_id': cost_line.product_id.id,
                    'account_id': cost_line.account_id.id,
                    'vendor_bill_id': cost_line.vendor_bill_id.id,
                    'source_move_line_id': cost_line.source_move_line_id.id,
                    'split_method': cost_line.split_method,
                    'amount_currency': cost_line.amount_currency,
                    'amount_company': cost_line.amount_company
                    or self._convert(cost_line.amount_currency,
                                     self.currency_id),
                })
        if values:
            for value in values:
                result = self.env['esy.purchase.additional.cost.result'].create({
                    'operation_id': operation.id,
                    'purchase_line_id': value['purchase_line'].id,
                    'product_id': value['product'].id,
                    'quantity': value['quantity'],
                    'unit_price': value['unit_price'],
                    'line_total': value['line_total'],
                })
                for wizard_cost_line_id, amount in value['shares'].items():
                    self.env['esy.purchase.additional.cost.share'].create({
                        'result_id': result.id,
                        'cost_line_id': operation_lines[wizard_cost_line_id].id,
                        'amount_company': amount,
                    })
        operation.signature = operation._make_signature()
        return operation, operation_lines

    def action_preview(self):
        self.ensure_one()
        values = self._compute_distribution()
        self.preview_line_ids = [(5, 0, 0)] + self._preview_values(values)
        # Persist the preview as the bill's draft operation so it reopens
        # with full details instead of an empty wizard.
        self._sync_operation(values, state='preview')
        return {
            'type': 'ir.actions.act_window',
            'name': _('إضافة التكاليف الإضافية'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_save_draft(self):
        self.ensure_one()
        if not self.vendor_bill_id:
            raise UserError(_('أنشئ فاتورة المورد أولاً، ثم أضف التكاليف الإضافية.'))
        operation, _lines = self._sync_operation(state='draft')
        operation.message_post(body=_(
            'حُفظت العملية كمسودة من معالج التكاليف الإضافية.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('عملية التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost',
            'res_id': operation.id,
            'view_mode': 'form',
            'target': 'current',
        }

    @api.onchange('apply_scope', 'selected_purchase_line_ids', 'currency_id',
                  'tax_mode', 'cost_line_ids')
    def _onchange_recompute_preview(self):
        if not self.purchase_order_id or not self.cost_line_ids:
            self.preview_line_ids = [(5, 0, 0)]
            return
        if any(not line.amount_currency for line in self.cost_line_ids):
            self.preview_line_ids = [(5, 0, 0)]
            return
        try:
            values = self._compute_distribution()
        except UserError:
            self.preview_line_ids = [(5, 0, 0)]
            return
        self.preview_line_ids = [(5, 0, 0)] + self._preview_values(values)

    def _allocate_to_moves(self, purchase_line, amount, split_method):
        moves = purchase_line.move_ids.filtered(
            lambda move: move.state == 'done' and move.picking_id in self.picking_ids)
        bases = []
        for move in moves:
            if split_method == 'value':
                base = abs(move._get_value())
            else:
                base = move.product_uom._compute_quantity(
                    move.quantity, move.product_id.uom_id)
            bases.append(base)
        total_base = sum(bases) or len(moves)
        if not sum(bases):
            bases = [1.0] * len(moves)
            total_base = len(moves)
        rounding = self.company_currency_id.rounding or 0.01
        allocations = [
            float_round(amount * base / total_base,
                        precision_rounding=rounding, rounding_method='HALF-UP')
            for base in bases]
        difference = self.company_currency_id.round(amount - sum(allocations))
        if difference and allocations:
            allocations[-1] = self.company_currency_id.round(allocations[-1] + difference)
        return list(zip(moves, allocations))

    def action_apply(self):
        self.ensure_one()
        values = self._compute_distribution()
        operation, operation_cost_lines = self._sync_operation(
            values, state='preview')
        if not self.allow_duplicate:
            duplicate = self.env['esy.purchase.additional.cost'].search([
                ('id', '!=', operation.id),
                ('signature', '=', operation.signature),
                ('state', '=', 'done'),
            ], limit=1)
            if duplicate:
                raise UserError(_(
                    'هذه التكاليف سبق تحميلها في العملية %s. '
                    'راجع سجل العمليات، أو فعّل خيار السماح بعملية مطابقة إذا كانت تكلفة جديدة فعلاً.')
                    % duplicate.name)
        independent_bills = self.cost_line_ids.mapped('vendor_bill_id')
        landed_vendor_bill = (
            independent_bills if len(independent_bills) == 1 else self.vendor_bill_id)
        landed = self.env['stock.landed.cost'].create({
            'date': operation.date,
            'target_model': 'picking',
            'picking_ids': [(6, 0, self.picking_ids.ids)],
            'vendor_bill_id': landed_vendor_bill.id,
            'company_id': self.company_id.id,
            'description': _('عملية التكاليف الإضافية %s لأمر الشراء %s') % (
                operation.name, self.purchase_order_id.name),
        })
        landed_cost_lines = {}
        for cost_line in self.cost_line_ids:
            landed_cost_lines[cost_line.id] = self.env['stock.landed.cost.lines'].create({
                'cost_id': landed.id,
                'name': cost_line.name,
                'product_id': cost_line.product_id.id,
                'price_unit': cost_line.amount_company,
                'split_method': CORE_SPLIT_METHOD[cost_line.split_method],
                'account_id': cost_line.account_id.id,
            })
        # Core normally distributes over every move in the picking. Creating the
        # adjustment lines ourselves is the supported core data path that makes
        # a selected-lines subset exact; button_validate then performs the
        # valuation, AVCO/FIFO and journal-entry work.
        for value in values:
            purchase_line = value['purchase_line']
            for cost_line in self.cost_line_ids:
                amount = value['shares'][cost_line.id]
                for move, allocated in self._allocate_to_moves(
                        purchase_line, amount, cost_line.split_method):
                    qty = move.product_uom._compute_quantity(
                        move.quantity, move.product_id.uom_id)
                    self.env['stock.valuation.adjustment.lines'].create({
                        'cost_id': landed.id,
                        'cost_line_id': landed_cost_lines[cost_line.id].id,
                        'move_id': move.id,
                        'product_id': move.product_id.id,
                        'quantity': qty,
                        'weight': qty * (move.product_id.weight or 0.0),
                        'volume': qty * (move.product_id.volume or 0.0),
                        'former_cost': move._get_value(),
                        'additional_landed_cost': allocated,
                    })
        landed.button_validate()
        operation.write({'landed_cost_id': landed.id, 'state': 'done'})
        if self.service_bill_ids:
            operation.message_post(body=_(
                'حُمّلت بنود من فواتير الخدمات: %s.')
                % '، '.join(self.service_bill_ids.mapped('name')))
        operation.message_post(body=_(
            'نُفذت التكاليف الإضافية وحُمّلت على المخزون بالتكلفة المخزنية %s.')
            % landed.name)
        return {
            'type': 'ir.actions.act_window',
            'name': _('عملية التكاليف الإضافية'),
            'res_model': 'esy.purchase.additional.cost',
            'res_id': operation.id,
            'view_mode': 'form',
            'target': 'current',
        }


class EsyPurchaseAdditionalCostWizardLine(models.TransientModel):
    _name = 'esy.purchase.additional.cost.wizard.line'
    _description = 'بند تكلفة في معالج التكاليف الإضافية'
    _order = 'sequence, id'

    wizard_id = fields.Many2one(
        'esy.purchase.additional.cost.wizard', 'المعالج',
        required=True, ondelete='cascade')
    sequence = fields.Integer('التسلسل', default=10)
    cost_type = fields.Selection(COST_TYPES, 'نوع التكلفة', required=True, default='shipping')
    name = fields.Char('الوصف', required=True)
    product_id = fields.Many2one(
        'product.product', 'منتج الخدمة', required=True,
        domain="[('type', '=', 'service')]")
    account_id = fields.Many2one('account.account', 'حساب التكلفة', required=True)
    vendor_bill_id = fields.Many2one(
        'account.move', 'فاتورة مستقلة', domain="[('move_type', '=', 'in_invoice')]")
    source_move_line_id = fields.Many2one(
        'account.move.line', 'سطر فاتورة الخدمات', readonly=True, copy=False,
        help='سطر فاتورة الخدمات الذي أُنشئ منه هذا البند تلقائياً، إن وجد.')
    split_method = fields.Selection(
        SPLIT_METHODS, 'طريقة التوزيع', required=True, default='quantity')
    amount_currency = fields.Monetary(
        'المبلغ', currency_field='currency_id', required=True)
    amount_company = fields.Monetary(
        'المبلغ بعملة الشركة', currency_field='company_currency_id', readonly=True)
    currency_id = fields.Many2one(
        'res.currency', related='wizard_id.currency_id', readonly=True)
    company_currency_id = fields.Many2one(
        'res.currency', related='wizard_id.company_currency_id', readonly=True)

    @api.onchange('cost_type')
    def _onchange_cost_type(self):
        labels = dict(COST_TYPES)
        if not self.name or self.name in labels.values():
            self.name = labels[self.cost_type]
        product = self.wizard_id._product_for_type(self.cost_type)
        if product:
            self.product_id = product
        if not self.account_id:
            self.account_id = self.wizard_id._default_expense_account(
                self.wizard_id.company_id or self.env.company)

    @api.onchange('vendor_bill_id')
    def _onchange_vendor_bill(self):
        if not self.vendor_bill_id:
            return
        bill = self.vendor_bill_id
        amount = bill.amount_untaxed if self.wizard_id.tax_mode == 'untaxed' else bill.amount_total
        if bill.currency_id != self.wizard_id.currency_id:
            amount = bill.currency_id._convert(
                amount, self.wizard_id.currency_id, self.wizard_id.company_id,
                bill.invoice_date or bill.date or fields.Date.context_today(self))
        self.amount_currency = amount
        if bill.partner_id:
            self.name = '%s — %s' % (dict(COST_TYPES)[self.cost_type], bill.partner_id.name)


class EsyPurchaseAdditionalCostWizardPreview(models.TransientModel):
    _name = 'esy.purchase.additional.cost.wizard.preview'
    _description = 'معاينة توزيع التكاليف الإضافية'
    _order = 'id'

    wizard_id = fields.Many2one(
        'esy.purchase.additional.cost.wizard', 'المعالج',
        required=True, ondelete='cascade')
    purchase_line_id = fields.Many2one('purchase.order.line', 'سطر أمر الشراء', readonly=True)
    product_id = fields.Many2one('product.product', 'الصنف', readonly=True)
    quantity = fields.Float('الكمية', digits='Product Unit of Measure', readonly=True)
    unit_price = fields.Monetary(
        'سعر الشراء الأصلي', currency_field='company_currency_id', readonly=True)
    line_total = fields.Monetary(
        'إجمالي قيمة الصنف', currency_field='company_currency_id', readonly=True)
    shipping_share = fields.Monetary(
        'الشحن والنقل', currency_field='company_currency_id', readonly=True)
    customs_share = fields.Monetary(
        'الجمارك والتخليص', currency_field='company_currency_id', readonly=True)
    insurance_share = fields.Monetary(
        'التأمين', currency_field='company_currency_id', readonly=True)
    handling_share = fields.Monetary(
        'التحميل والتنزيل', currency_field='company_currency_id', readonly=True)
    other_share = fields.Monetary(
        'أخرى', currency_field='company_currency_id', readonly=True)
    total_loaded = fields.Monetary(
        'إجمالي التكاليف المحملة', currency_field='company_currency_id', readonly=True)
    additional_unit_cost = fields.Monetary(
        'التكلفة الإضافية للوحدة', currency_field='company_currency_id', readonly=True)
    final_unit_cost = fields.Monetary(
        'التكلفة النهائية للوحدة', currency_field='company_currency_id', readonly=True)
    company_currency_id = fields.Many2one(
        'res.currency', related='wizard_id.company_currency_id', readonly=True)

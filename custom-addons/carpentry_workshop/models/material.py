from odoo import api, fields, models


class CarpentryMaterial(models.Model):
    _name = 'carpentry.material'
    _description = 'خامة'
    _order = 'name'

    name = fields.Char('الخامة', required=True)
    unit = fields.Char('الوحدة', default='قطعة')
    cost = fields.Float('تكلفة الوحدة')
    product_id = fields.Many2one('product.product', 'منتج المخزون')
    min_qty = fields.Float('الحد الأدنى')
    move_ids = fields.One2many('carpentry.material.move', 'material_id', 'الحركات')
    qty_available = fields.Float('المتوفر', compute='_compute_qty', store=True)
    low_stock = fields.Boolean('مخزون منخفض', compute='_compute_qty', store=True)
    active = fields.Boolean('نشط', default=True)

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for mat in self:
            if mat.product_id and not mat.cost:
                mat.cost = mat.product_id.standard_price

    @api.model
    def _link_seed_products(self, *pairs):
        """Seed helper (data/products.xml): link each material to the
        variant of its product template. pairs = (material_id, tmpl_id)."""
        for material_id, template_id in pairs:
            material = self.browse(material_id)
            template = self.env['product.template'].browse(template_id)
            if material.exists() and template.exists():
                material.product_id = template.product_variant_id.id

    @api.depends('move_ids.qty', 'move_ids.move_type', 'min_qty')
    def _compute_qty(self):
        for mat in self:
            total = 0.0
            for move in mat.move_ids:
                total += move.qty if move.move_type == 'in' else -move.qty
            mat.qty_available = total
            mat.low_stock = mat.min_qty > 0 and total <= mat.min_qty


class CarpentryMaterialMove(models.Model):
    _name = 'carpentry.material.move'
    _description = 'حركة مخزون'
    _order = 'date desc, id desc'

    material_id = fields.Many2one('carpentry.material', 'الخامة', required=True, ondelete='cascade')
    date = fields.Date('التاريخ', default=fields.Date.context_today, required=True)
    move_type = fields.Selection([('in', 'وارد (شراء)'), ('out', 'صادر (استهلاك)')],
                                 'النوع', default='in', required=True)
    qty = fields.Float('الكمية', required=True)
    order_id = fields.Many2one('carpentry.order', 'الطلب')
    note = fields.Char('ملاحظة')


class CarpentryOrderMaterial(models.Model):
    _name = 'carpentry.order.material'
    _description = 'خامة مستخدمة في طلب'

    order_id = fields.Many2one('carpentry.order', required=True, ondelete='cascade')
    material_id = fields.Many2one('carpentry.material', 'الخامة', required=True)
    product_id = fields.Many2one('product.product', 'المنتج',
                                 related='material_id.product_id',
                                 store=True, readonly=False)
    qty = fields.Float('الكمية', default=1.0)
    unit = fields.Char(related='material_id.unit', string='الوحدة')
    cost = fields.Float(related='material_id.cost', string='التكلفة')
    subtotal = fields.Float('المجموع', compute='_compute_subtotal')
    consumed = fields.Boolean('خُصمت من المخزون', readonly=True, copy=False)
    consumed_stock = fields.Boolean('خُصمت من مخزون أودو', readonly=True, copy=False)

    @api.depends('qty', 'cost')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.qty * line.cost

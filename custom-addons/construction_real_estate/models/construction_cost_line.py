from odoo import api, fields, models


class ConstructionCostLine(models.Model):
    _name = 'construction.cost.line'
    _description = 'Construction Budget / Cost Item'
    _order = 'project_id, sequence, id'

    sequence = fields.Integer(default=10)
    project_id = fields.Many2one('construction.project', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='project_id.company_id', store=True, readonly=True)
    currency_id = fields.Many2one(related='project_id.currency_id', store=True, readonly=True)
    product_id = fields.Many2one('product.product', string='Material / Service')
    category_id = fields.Many2one('construction.cost.category', string='Cost Category', ondelete='restrict')
    name = fields.Char(required=True)
    supplier_id = fields.Many2one('res.partner', string='Supplier / Contractor', domain=[('supplier_rank', '>', 0)])
    quantity = fields.Float(default=1, required=True)
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure')
    unit_cost = fields.Monetary(currency_field='currency_id', required=True)
    total_cost = fields.Monetary(compute='_compute_total_cost', currency_field='currency_id', store=True)
    state = fields.Selection([('planned', 'Planned'), ('ordered', 'Ordered'), ('done', 'Done')], default='planned')
    purchase_order_id = fields.Many2one('purchase.order', string='Purchase Order', readonly=True)

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.name = self.product_id.display_name
            self.unit_cost = self.product_id.standard_price
            self.uom_id = self.product_id.uom_id

    @api.depends('quantity', 'unit_cost')
    def _compute_total_cost(self):
        for line in self:
            line.total_cost = line.quantity * line.unit_cost

    def action_create_purchase_order(self):
        self.ensure_one()
        from odoo.exceptions import UserError
        if not self.supplier_id:
            raise UserError('Set a supplier / contractor on this cost item first.')
        if not self.product_id:
            raise UserError('Select a product before creating a purchase order.')
        if self.purchase_order_id:
            return {
                'type': 'ir.actions.act_window', 'res_model': 'purchase.order',
                'res_id': self.purchase_order_id.id, 'view_mode': 'form', 'target': 'current',
            }
        order = self.env['purchase.order'].create({
            'partner_id': self.supplier_id.id,
            'company_id': self.company_id.id,
            'order_line': [(0, 0, {
                'product_id': self.product_id.id,
                'name': self.name,
                'product_qty': self.quantity,
                'product_uom_id': self.uom_id.id or self.product_id.uom_id.id,
                'price_unit': self.unit_cost,
                'date_planned': fields.Datetime.now(),
            })],
        })
        self.purchase_order_id = order
        self.state = 'ordered'
        return {
            'type': 'ir.actions.act_window', 'res_model': 'purchase.order',
            'res_id': order.id, 'view_mode': 'form', 'target': 'current',
        }

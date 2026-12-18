from odoo import fields, models


class StockMove(models.Model):
    _inherit = 'stock.move'

    carpentry_order_id = fields.Many2one('carpentry.order', 'طلب منجرة',
                                         index=True, copy=False)

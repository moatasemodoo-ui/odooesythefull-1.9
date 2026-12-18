from odoo import models, _
from odoo.exceptions import UserError


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def action_open_warehouse_stock(self):
        self.ensure_one()
        if not self.product_id or self.display_type:
            raise UserError(_("Please select a product first."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Stock by Warehouse: %s", self.product_id.display_name),
            "res_model": "sale.stock.warehouse.wizard",
            "view_mode": "form",
            "views": [(self.env.ref(
                "sale_stock_by_warehouse.view_sale_stock_warehouse_wizard_form"
            ).id, "form")],
            "target": "new",
            "context": {
                "default_product_id": self.product_id.id,
                "default_company_id": self.order_id.company_id.id,
                "default_order_line_id": self.id,
            },
        }

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SaleStockWarehouseWizard(models.TransientModel):
    _name = "sale.stock.warehouse.wizard"
    _description = "Product Stock by Warehouse"

    product_id = fields.Many2one("product.product", string="Product", readonly=True)
    company_id = fields.Many2one("res.company", string="Company", readonly=True)
    order_line_id = fields.Many2one("sale.order.line", string="Sales Order Line", readonly=True)
    line_ids = fields.One2many(
        "sale.stock.warehouse.wizard.line", "wizard_id", string="Warehouses", readonly=True
    )
    total_on_hand = fields.Float(string="Total On Hand", compute="_compute_totals", digits="Product Unit")
    total_reserved = fields.Float(string="Total Reserved", compute="_compute_totals", digits="Product Unit")
    total_available = fields.Float(string="Total Available", compute="_compute_totals", digits="Product Unit")

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        product_id = values.get("product_id") or self.env.context.get("default_product_id")
        company_id = values.get("company_id") or self.env.context.get("default_company_id")
        if not product_id:
            return values

        product = self.env["product.product"].browse(product_id).exists()
        if not product:
            raise UserError(_("The selected product no longer exists."))

        company = self.env["res.company"].browse(company_id).exists() if company_id else self.env.company
        warehouses = self.env["stock.warehouse"].with_company(company).search([
            ("company_id", "=", company.id)
        ], order="name")

        rows = []
        Quant = self.env["stock.quant"].with_company(company)
        for warehouse in warehouses:
            locations = self.env["stock.location"].search([
                ("id", "child_of", warehouse.view_location_id.id),
                ("usage", "=", "internal"),
                ("company_id", "in", [False, company.id]),
            ])
            quants = Quant.search([
                ("product_id", "=", product.id),
                ("location_id", "in", locations.ids),
                ("company_id", "=", company.id),
            ])
            on_hand = sum(quants.mapped("quantity"))
            reserved = sum(quants.mapped("reserved_quantity"))
            rows.append((0, 0, {
                "warehouse_id": warehouse.id,
                "on_hand": on_hand,
                "reserved": reserved,
                "available": on_hand - reserved,
            }))
        values.update({
            "product_id": product.id,
            "company_id": company.id,
            "line_ids": rows,
        })
        return values

    @api.depends("line_ids.on_hand", "line_ids.reserved", "line_ids.available")
    def _compute_totals(self):
        for wizard in self:
            wizard.total_on_hand = sum(wizard.line_ids.mapped("on_hand"))
            wizard.total_reserved = sum(wizard.line_ids.mapped("reserved"))
            wizard.total_available = sum(wizard.line_ids.mapped("available"))


class SaleStockWarehouseWizardLine(models.TransientModel):
    _name = "sale.stock.warehouse.wizard.line"
    _description = "Stock by Warehouse Line"
    _order = "warehouse_id"

    wizard_id = fields.Many2one("sale.stock.warehouse.wizard", required=True, ondelete="cascade")
    warehouse_id = fields.Many2one("stock.warehouse", string="Warehouse", readonly=True)
    on_hand = fields.Float(string="On Hand", readonly=True, digits="Product Unit")
    reserved = fields.Float(string="Reserved", readonly=True, digits="Product Unit")
    available = fields.Float(string="Available", readonly=True, digits="Product Unit")

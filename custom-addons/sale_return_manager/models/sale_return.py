from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class SaleReturn(models.Model):
    _name = "sale.return"
    _description = "Sales Return"
    _order = "id desc"

    # Full POS refund path (tracking only — no credit note, no picking):
    #   1. Original POS order (pos_order_id): the sale the customer paid
    #      for in the POS session.
    #   2. POS refund order (refund_pos_order_id): the cashier creates
    #      this in the POS session (negative quantities). It is what
    #      actually pays the customer back and returns the goods to
    #      stock, through the native POS flow.
    #   3. This sale.return record: the single back-office record of
    #      the return, linked to the refund order via
    #      refund_pos_order_id. _process_pos_return() only validates
    #      and closes it; it never creates an account.move or a
    #      stock.picking, because that would refund / restock twice.

    name = fields.Char(required=True, default="New", copy=False)
    sale_order_id = fields.Many2one("sale.order", string="Sales Order", compute="_compute_sale_order", store=True, readonly=True)
    # POS returns: a POS order has no sale.order.line, so it is tracked
    # here by reference instead of going through the sale-order credit
    # note / picking flow (see _process_pos_return).
    pos_order_id = fields.Many2one("pos.order", string="POS Order")
    refund_pos_order_id = fields.Many2one(
        "pos.order", string="POS Refund Order", copy=False,
        help="POS refund order that actually pays the customer back and "
        "returns the goods to stock. The original POS order is kept in "
        "POS Order; this field links the back-office return record to "
        "the refund order. Full path: original POS order -> POS refund "
        "order -> this tracking-only return record.")
    source_type = fields.Selection(
        [("sale", "Sale Order"), ("pos", "POS Order")],
        string="Source", compute="_compute_source_type", store=True, readonly=True)
    partner_id = fields.Many2one("res.partner", string="Customer", required=True)
    user_id = fields.Many2one(related="sale_order_id.user_id", store=True, readonly=True, string="Salesperson")
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    line_ids = fields.One2many("sale.return.line", "return_id", string="Return Lines")
    state = fields.Selection([("draft", "Draft"), ("done", "Processed")], default="draft", required=True, copy=False)
    credit_note_ids = fields.Many2many("account.move", string="Credit Notes", readonly=True, copy=False)
    picking_ids = fields.Many2many("stock.picking", string="Stock Transfers", readonly=True, copy=False)
    credit_note_count = fields.Integer(compute="_compute_operation_counts")
    picking_count = fields.Integer(compute="_compute_operation_counts")

    @api.depends("credit_note_ids", "picking_ids")
    def _compute_operation_counts(self):
        for rec in self:
            rec.credit_note_count = len(rec.credit_note_ids)
            rec.picking_count = len(rec.picking_ids)

    def action_view_credit_notes(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Credit Notes"),
            "res_model": "account.move", "view_mode": "list,form",
            "domain": [("id", "in", self.credit_note_ids.ids)],
        }

    def action_view_pickings(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Return Transfers"),
            "res_model": "stock.picking", "view_mode": "list,form",
            "domain": [("id", "in", self.picking_ids.ids)],
        }

    def action_print_return(self):
        return self.env.ref("sale_return_manager.action_report_sale_return").report_action(self)

    @api.depends("pos_order_id")
    def _compute_source_type(self):
        for rec in self:
            rec.source_type = "pos" if rec.pos_order_id else "sale"

    @api.depends("line_ids.sale_line_id.order_id")
    def _compute_sale_order(self):
        for rec in self:
            orders = rec.line_ids.mapped("sale_line_id.order_id")
            rec.sale_order_id = orders[0] if orders and len(orders) == 1 else False

    @api.onchange("pos_order_id")
    def _onchange_pos_order_id(self):
        for rec in self:
            # A refund order belongs to one original order; changing the
            # original invalidates any previously linked refund order.
            rec.refund_pos_order_id = False
            if not rec.pos_order_id:
                continue
            if rec.pos_order_id.partner_id:
                rec.partner_id = rec.pos_order_id.partner_id
            rec.line_ids = [(5, 0, 0)] + [
                (0, 0, {
                    "product_id": line.product_id.id,
                    "pos_order_line_id": line.id,
                    "return_qty": line.qty,
                    "return_type": "good",
                })
                for line in rec.pos_order_id.lines
                if line.qty > 0
            ]

    @api.onchange("partner_id")
    def _onchange_partner_id(self):
        for rec in self:
            rec.line_ids = [(5, 0, 0)]

    @api.constrains("pos_order_id", "refund_pos_order_id")
    def _check_refund_pos_order(self):
        for rec in self:
            refund = rec.refund_pos_order_id
            if not refund:
                continue
            if not rec.pos_order_id:
                raise ValidationError(_("A POS refund order can only be linked when the original POS order is set."))
            if refund == rec.pos_order_id:
                raise ValidationError(_("The POS refund order must be different from the original POS order."))
            if refund.partner_id and refund.partner_id != rec.partner_id:
                raise ValidationError(_("The POS refund order customer must match the return customer."))
            # A native POS refund order carries the refunded goods as
            # negative lines; a normal (positive) order is not a refund.
            if not any(line.qty < 0 for line in refund.lines):
                raise ValidationError(_("The selected order is not a POS refund order: refund orders contain negative quantities."))
            # When the POS core records which order a refund refunds
            # (refunded_order_id), a refund of another order must not be
            # linked here. If the core field is absent or unset (e.g. a
            # manually created refund), only the checks above apply.
            if "refunded_order_id" in self.env["pos.order"]._fields:
                refunded = refund.refunded_order_id
                if refunded and refunded != rec.pos_order_id:
                    raise ValidationError(_("The POS refund order refunds a different POS order."))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("sale.return") or "New"
        return super().create(vals_list)

    def action_process(self):
        for rec in self:
            if rec.state != "draft":
                raise UserError(_("This return has already been processed."))
            if not rec.line_ids:
                raise UserError(_("Add at least one return line."))
            if rec.pos_order_id:
                rec._process_pos_return()
                continue
            orders = rec.line_ids.mapped("sale_line_id.order_id")
            if any(not line.sale_line_id for line in rec.line_ids) or len(orders) != 1:
                raise UserError(_("Select a related confirmed sales order for every product. All lines must belong to the same order."))
            if orders.partner_id != rec.partner_id:
                raise UserError(_("The selected sales order customer must match the return customer."))
            if rec.sale_order_id.state not in ("sale", "done"):
                raise UserError(_("Only confirmed sales orders can be returned."))
            if any(line.return_qty <= 0 for line in rec.line_ids):
                raise ValidationError(_("Return quantities must be greater than zero."))
            credits = self.env["account.move"]
            pickings = self.env["stock.picking"]
            credit_lines = rec.line_ids.filtered(lambda l: l.return_type in ("good", "damaged"))
            if credit_lines:
                credits |= rec._create_and_post_credit_note(credit_lines)
            for line in rec.line_ids:
                source, destination = line._locations()
                pickings |= rec._create_and_validate_picking(line, source, destination)
            rec.write({"state": "done", "credit_note_ids": [(6, 0, credits.ids)], "picking_ids": [(6, 0, pickings.ids)]})
        return True

    def _process_pos_return(self):
        """Validate and close a POS-sourced return (tracking only).

        Full refund path:
            original POS order (pos_order_id)
              -> POS refund order (refund_pos_order_id), created by the
                 cashier in the POS session
              -> this sale.return record, linked to the refund order.

        A POS return's money and stock already move through the native
        POS refund: the cashier creates a refund ``pos.order`` in the
        POS session, which is what pays the customer back and returns
        the goods to stock. Creating a credit note here would refund
        the customer twice, and creating a second stock picking would
        return the same goods twice. This method therefore only
        validates the return against the POS order and marks it done,
        keeping ``sale.return`` as the single back-office record of
        the return. No ``account.move`` and no ``stock.picking`` are
        created for POS returns.
        """
        self.ensure_one()
        pos_order = self.pos_order_id
        if any(not line.pos_order_line_id for line in self.line_ids):
            raise UserError(_("Select a related POS order line for every product."))
        if any(line.pos_order_line_id.order_id != pos_order for line in self.line_ids):
            raise UserError(_("All return lines must belong to the selected POS order."))
        if pos_order.partner_id and pos_order.partner_id != self.partner_id:
            raise UserError(_("The selected POS order customer must match the return customer."))
        if pos_order.state not in ("paid", "done", "invoiced"):
            raise UserError(_("Only paid or posted POS orders can be returned."))
        if self.refund_pos_order_id and self.refund_pos_order_id.state not in ("paid", "done", "invoiced"):
            raise UserError(_("The linked POS refund order must be paid or posted before the return is processed."))
        if any(line.return_qty <= 0 for line in self.line_ids):
            raise ValidationError(_("Return quantities must be greater than zero."))
        self.write({"state": "done"})

    def _create_and_post_credit_note(self, lines):
        self.ensure_one()
        invoices = self.sale_order_id.invoice_ids.filtered(lambda m: m.move_type == "out_invoice" and m.state == "posted")
        if not invoices:
            raise UserError(_("No posted customer invoice was found for this order."))
        invoice = invoices[-1]
        invoice_lines = []
        for line in lines:
            source_line = line.sale_line_id
            original = invoice.invoice_line_ids.filtered(lambda il: source_line in il.sale_line_ids and il.display_type == "product")[:1]
            if not original:
                raise UserError(_("Could not find the invoiced line for %s.") % line.product_id.display_name)
            invoice_lines.append((0, 0, {
                "product_id": line.product_id.id,
                "name": original.name,
                "quantity": line.return_qty,
                "price_unit": original.price_unit,
                "discount": original.discount,
                "tax_ids": [(6, 0, original.tax_ids.ids)],
                "account_id": original.account_id.id,
                "sale_line_ids": [(6, 0, source_line.ids)],
            }))
        credit = self.env["account.move"].create({
            "move_type": "out_refund",
            "partner_id": self.partner_id.id,
            "company_id": self.company_id.id,
            "currency_id": invoice.currency_id.id,
            "journal_id": invoice.journal_id.id,
            "invoice_origin": self.sale_order_id.name,
            "ref": _("Return %s") % self.name,
            "invoice_line_ids": invoice_lines,
        })
        credit.action_post()
        return credit

    def _create_and_validate_picking(self, line, source, destination):
        self.ensure_one()
        warehouse = self.sale_order_id.warehouse_id
        if line.return_type == "exchange":
            picking_type = warehouse.out_type_id
        else:
            picking_type = warehouse.in_type_id
        picking = self.env["stock.picking"].create({
            "picking_type_id": picking_type.id,
            "location_id": source.id,
            "location_dest_id": destination.id,
            "partner_id": self.partner_id.id,
            "origin": self.name,
            "company_id": self.company_id.id,
            "move_ids": [(0, 0, {
                "product_id": line.product_id.id,
                "product_uom": line.product_id.uom_id.id,
                "product_uom_qty": line.return_qty,
                "location_id": source.id,
                "location_dest_id": destination.id,
                "company_id": self.company_id.id,
            })],
        })
        # Keep the stock transfer in draft for warehouse review and confirmation.
        return picking


class SaleReturnLine(models.Model):
    _name = "sale.return.line"
    _description = "Sales Return Line"

    return_id = fields.Many2one("sale.return", required=True, ondelete="cascade")
    product_id = fields.Many2one("product.product", string="Product", required=True, domain=[("sale_ok", "=", True)])
    sale_line_id = fields.Many2one("sale.order.line", string="Related Sales Order")
    pos_order_line_id = fields.Many2one("pos.order.line", string="POS Order Line")
    sale_order_name = fields.Char(related="sale_line_id.order_id.name", string="Sales Order", readonly=True)
    pos_order_name = fields.Char(related="pos_order_line_id.order_id.name", string="POS Order", readonly=True)
    invoiced_qty = fields.Float(related="sale_line_id.qty_invoiced", string="Invoiced Quantity", readonly=True, digits="Product Unit")
    returnable_qty = fields.Float(compute="_compute_returnable_qty", string="Returnable Quantity", digits="Product Unit")
    return_qty = fields.Float(string="Return Quantity", required=True, digits="Product Unit")
    return_type = fields.Selection([
        ("damaged", "Damaged Return"),
        ("good", "Good Return"),
        ("exchange", "Exchange / Stock Only"),
    ], string="Return Type", required=True, default="good")
    scrap_location_id = fields.Many2one("stock.location", string="Scrap Location", domain="[('usage', '=', 'inventory'), ('company_id', 'in', [False, company_id])]")
    company_id = fields.Many2one(related="return_id.company_id", store=True)

    @api.onchange("product_id")
    def _onchange_product_id(self):
        self.sale_line_id = False
        self.pos_order_line_id = False
        self.return_qty = 0.0

    @api.onchange("sale_line_id")
    def _onchange_sale_line_id(self):
        if self.sale_line_id:
            self.product_id = self.sale_line_id.product_id

    @api.onchange("pos_order_line_id")
    def _onchange_pos_order_line_id(self):
        if self.pos_order_line_id:
            self.product_id = self.pos_order_line_id.product_id

    @api.depends("sale_line_id.qty_invoiced", "sale_line_id.qty_delivered", "pos_order_line_id.qty")
    def _compute_returnable_qty(self):
        for line in self:
            if line.pos_order_line_id:
                prior = self.search([
                    ("pos_order_line_id", "=", line.pos_order_line_id.id),
                    ("return_id.state", "=", "done"),
                ]) if line.pos_order_line_id else self.browse()
                returned = sum(prior.mapped("return_qty"))
                line.returnable_qty = max(line.pos_order_line_id.qty - returned, 0.0)
            elif line.sale_line_id:
                prior = self.search([
                    ("sale_line_id", "=", line.sale_line_id.id),
                    ("return_id.state", "=", "done"),
                ]) if line.sale_line_id else self.browse()
                # Credit-noted returns already reduce qty_invoiced. Only stock-only exchanges
                # need a separate subtraction to prevent returning the same units twice.
                returned = sum(prior.filtered(lambda r: r.return_type == "exchange").mapped("return_qty"))
                line.returnable_qty = max(line.sale_line_id.qty_invoiced - returned, 0.0)
            else:
                line.returnable_qty = 0.0

    @api.constrains("sale_line_id", "pos_order_line_id")
    def _check_one_source_line(self):
        for line in self:
            if bool(line.sale_line_id) == bool(line.pos_order_line_id):
                raise ValidationError(
                    _("Each return line must refer to exactly one source: "
                      "a sales order line or a POS order line."))

    @api.constrains("return_qty", "sale_line_id", "pos_order_line_id")
    def _check_returnable(self):
        for line in self:
            if line.return_qty < 0 or line.return_qty > line.returnable_qty:
                raise ValidationError(_("Return quantity cannot exceed the remaining returnable quantity."))

    def _locations(self):
        self.ensure_one()
        if self.pos_order_line_id:
            # POS returns never create pickings here (see
            # SaleReturn._process_pos_return); stock moves belong to the
            # native POS refund.
            raise UserError(_("POS return lines do not create stock transfers."))
        warehouse = self.return_id.sale_order_id.warehouse_id
        if self.return_type == "exchange":
            scrap = self.env["stock.location"].search([
                ("usage", "=", "inventory"),
                ("company_id", "in", [False, self.return_id.company_id.id]),
            ], order="company_id desc, id", limit=1)
            scrap = self.scrap_location_id or scrap
            if not scrap:
                raise UserError(_("No scrap location is configured for this company."))
            return warehouse.lot_stock_id, scrap
        source = self.return_id.partner_id.with_company(self.return_id.company_id).property_stock_customer
        if self.return_type == "damaged":
            scrap = self.env["stock.location"].search([
                ("usage", "=", "inventory"),
                ("company_id", "in", [False, self.return_id.company_id.id]),
            ], order="company_id desc, id", limit=1)
            scrap = self.scrap_location_id or scrap
            if not scrap:
                raise UserError(_("No scrap location is configured for this company."))
            return source, scrap
        return source, warehouse.lot_stock_id

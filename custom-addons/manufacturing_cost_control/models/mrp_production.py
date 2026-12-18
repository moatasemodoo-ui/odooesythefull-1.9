# -*- coding: utf-8 -*-
# Part of Manufacturing Cost Control (maintained OdooESY fork, 19.0.1.1.0).
# Odoo 19 field audit: ``qty_produced``, ``product_qty`` and the raw
# moves' ``product_uom_qty`` provably exist on this build; direct
# access replaces the original defensive getattr() calls.
# Odoo 19 VALUATION CHANGE: this build has no ``stock.valuation.layer``
# model at all — Odoo 19 moved valuation onto ``stock.move.value``.
# The shipped source read SVLs and would raise KeyError on the
# first MO; actual material/output values are now READ from the
# moves' own ``value`` (same signed semantics: consumption moves
# negative, receipts positive) — never created or modified.
from odoo import api, fields, models


class MrpProduction(models.Model):
    _inherit = "mrp.production"

    mcc_standard_labor_cost = fields.Monetary(
        string="Standard Labor Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_actual_labor_cost = fields.Monetary(
        string="Actual Labor Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_labor_variance = fields.Monetary(
        string="Labor Cost Variance", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_planned_material_cost = fields.Monetary(
        string="Estimated Material Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_actual_material_cost = fields.Monetary(
        string="Actual Material Valuation", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_actual_total_cost = fields.Monetary(
        string="Analytical Actual Manufacturing Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_actual_unit_cost = fields.Monetary(
        string="Analytical Actual Unit Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_cost_variance = fields.Monetary(
        string="Actual vs Estimated Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_output_valuation = fields.Monetary(
        string="Finished Goods Stock Valuation", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
    )
    mcc_currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", readonly=True,
    )
    # Item 7: by-products and manufacturing waste, split out so the
    # cost report reconciles instead of hiding both inside totals.
    mcc_byproduct_valuation = fields.Monetary(
        string="By-Products Valuation", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
        help="Value allocated to by-products by their cost share (%).",
    )
    mcc_finished_valuation = fields.Monetary(
        string="Finished Product Valuation",
        compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
        help="Output valuation minus by-products valuation.",
    )
    mcc_scrap_qty = fields.Float(
        string="Scrap / Waste Quantity", compute="_compute_mcc_cost_summary",
        digits="Product Unit",
        help="Total quantity scrapped on this manufacturing order.",
    )
    mcc_scrap_cost = fields.Monetary(
        string="Scrap / Waste Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
        help="Stock valuation of done scraps linked to this order.",
    )
    mcc_net_total_cost = fields.Monetary(
        string="Net Manufacturing Cost", compute="_compute_mcc_cost_summary",
        currency_field="mcc_currency_id",
        help="Material + labor + scrap/waste cost - by-products "
             "valuation: the cost the finished product must absorb.",
    )

    def _mcc_move_valuation(self, moves):
        """Read the moves' posted valuation only (``stock.move.value``,
        Odoo 19's replacement for valuation layers); never modify it.
        Non-done moves carry no value yet and contribute 0."""
        if not moves:
            return 0.0
        return sum(moves.mapped("value"))

    @api.depends(
        "workorder_ids.duration", "workorder_ids.duration_expected",
        "workorder_ids.workcenter_id.costs_hour",
        "move_raw_ids.product_uom_qty", "move_raw_ids.product_id.standard_price",
        "move_raw_ids.state", "move_finished_ids.state", "qty_produced",
        "move_finished_ids.value", "move_finished_ids.byproduct_id",
        "move_raw_ids.value",
        "scrap_ids.state", "scrap_ids.scrap_qty",
        "scrap_ids.move_ids.value",
    )
    def _compute_mcc_cost_summary(self):
        for mo in self:
            workorders = mo.workorder_ids
            standard_labor = sum(workorders.mapped("mcc_standard_labor_cost"))
            actual_labor = sum(workorders.mapped("mcc_actual_labor_cost"))

            # This is an estimate only: current product standard cost is not a historical
            # planned-cost snapshot. Actual consumption is taken from the moves' valuation.
            estimated_material = 0.0
            for move in mo.move_raw_ids:
                if move.state != "cancel":
                    estimated_material += move.product_uom_qty * \
                        float(move.product_id.standard_price or 0.0)

            actual_material = abs(self._mcc_move_valuation(mo.move_raw_ids))
            output_value = self._mcc_move_valuation(mo.move_finished_ids)
            byproduct_moves = mo.move_finished_ids.filtered(
                lambda m: m.byproduct_id
                or m.product_id != mo.product_id)
            byproduct_value = self._mcc_move_valuation(byproduct_moves)
            done_scraps = mo.scrap_ids.filtered(
                lambda s: s.state == "done")
            scrap_qty = sum(done_scraps.mapped("scrap_qty"))
            scrap_cost = sum(done_scraps.mapped("mcc_scrap_valuation"))
            total = actual_material + actual_labor
            net_total = total + scrap_cost - byproduct_value
            produced = float(mo.qty_produced or 0.0)
            if not produced:
                produced = float(mo.product_qty or 0.0)

            mo.mcc_standard_labor_cost = standard_labor
            mo.mcc_actual_labor_cost = actual_labor
            mo.mcc_labor_variance = actual_labor - standard_labor
            mo.mcc_planned_material_cost = estimated_material
            mo.mcc_actual_material_cost = actual_material
            mo.mcc_actual_total_cost = total
            # Item 7: unit cost is NET of by-product allocation and
            # includes scrap/waste absorbed by the finished product.
            # (Before, an MO with a 20% by-product showed unit 20
            # while the finished product was valued at 16.)
            mo.mcc_actual_unit_cost = \
                net_total / produced if produced else 0.0
            mo.mcc_byproduct_valuation = byproduct_value
            mo.mcc_finished_valuation = output_value - byproduct_value
            mo.mcc_scrap_qty = scrap_qty
            mo.mcc_scrap_cost = scrap_cost
            mo.mcc_net_total_cost = net_total
            mo.mcc_cost_variance = (actual_material + actual_labor) - (
                estimated_material + standard_labor
            )
            mo.mcc_output_valuation = output_value

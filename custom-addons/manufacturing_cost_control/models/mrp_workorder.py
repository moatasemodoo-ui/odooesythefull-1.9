# -*- coding: utf-8 -*-
# Part of Manufacturing Cost Control (maintained OdooESY fork, 19.0.1.1.0).
# Odoo 19 field audit: ``duration``, ``duration_expected`` and
# ``workcenter_id.costs_hour`` all provably exist on this build, so
# the original defensive getattr() calls were replaced with direct
# field access.  Read-only compute: nothing here writes business
# data or touches valuation/accounting.
from odoo import api, fields, models


class MrpWorkorder(models.Model):
    _inherit = "mrp.workorder"

    mcc_standard_duration_hours = fields.Float(
        string="Standard Duration (Hours)", compute="_compute_mcc_costs", store=True,
        digits=(16, 4),
    )
    mcc_actual_duration_hours = fields.Float(
        string="Actual Duration (Hours)", compute="_compute_mcc_costs", store=True,
        digits=(16, 4),
    )
    mcc_hourly_rate = fields.Monetary(
        string="Work Center Hourly Rate", compute="_compute_mcc_costs", store=True,
        currency_field="mcc_currency_id",
    )
    mcc_standard_labor_cost = fields.Monetary(
        string="Standard Labor Cost", compute="_compute_mcc_costs", store=True,
        currency_field="mcc_currency_id",
    )
    mcc_actual_labor_cost = fields.Monetary(
        string="Actual Labor Cost", compute="_compute_mcc_costs", store=True,
        currency_field="mcc_currency_id",
    )
    mcc_time_variance_hours = fields.Float(
        string="Time Variance (Hours)", compute="_compute_mcc_costs", store=True,
        digits=(16, 4),
    )
    mcc_labor_variance = fields.Monetary(
        string="Labor Cost Variance", compute="_compute_mcc_costs", store=True,
        currency_field="mcc_currency_id",
    )
    mcc_currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", readonly=True,
    )
    # Item 7: waste scrapped from this work order.
    mcc_scrap_qty = fields.Float(
        string="Scrap / Waste Quantity", compute="_compute_mcc_scrap",
        digits="Product Unit",
    )
    mcc_scrap_cost = fields.Monetary(
        string="Scrap / Waste Cost", compute="_compute_mcc_scrap",
        currency_field="mcc_currency_id",
    )

    @api.depends("scrap_ids.state", "scrap_ids.scrap_qty",
                 "scrap_ids.move_ids.value")
    def _compute_mcc_scrap(self):
        for wo in self:
            done = wo.scrap_ids.filtered(lambda s: s.state == "done")
            wo.mcc_scrap_qty = sum(done.mapped("scrap_qty"))
            wo.mcc_scrap_cost = sum(done.mapped("mcc_scrap_valuation"))

    @api.depends("duration", "duration_expected", "workcenter_id", "workcenter_id.costs_hour",
                 "company_id")
    def _compute_mcc_costs(self):
        for wo in self:
            # Odoo work-order duration fields are expressed in minutes.
            actual_minutes = float(wo.duration or 0.0)
            standard_minutes = float(wo.duration_expected or 0.0)
            rate = float(wo.workcenter_id.costs_hour or 0.0)
            actual_hours = actual_minutes / 60.0
            standard_hours = standard_minutes / 60.0
            wo.mcc_actual_duration_hours = actual_hours
            wo.mcc_standard_duration_hours = standard_hours
            wo.mcc_hourly_rate = rate
            wo.mcc_actual_labor_cost = actual_hours * rate
            wo.mcc_standard_labor_cost = standard_hours * rate
            wo.mcc_time_variance_hours = actual_hours - standard_hours
            wo.mcc_labor_variance = wo.mcc_actual_labor_cost - wo.mcc_standard_labor_cost

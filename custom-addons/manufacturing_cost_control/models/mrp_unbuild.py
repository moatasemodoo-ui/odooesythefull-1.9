# -*- coding: utf-8 -*-
# Part of Manufacturing Cost Control (maintained OdooESY fork, 19.0.1.1.0).
# Odoo 19 changes vs the shipped source:
# * ``mrp.unbuild.mo_id`` provably exists on this build — direct
#   access replaces the defensive field-name loop.
# * Returned-material value is no longer hardcoded to 0.0.  It is
#   computed from the unbuild's OWN return moves (``produce_line_ids``
#   — the moves that put the components back into stock) through
#   their posted valuation (``stock.move.value`` — Odoo 19 has no
#   stock.valuation.layer model): the authoritative source, read
#   only.  The original consumed labor stays in its own field,
#   labelled and treated as non-recoverable, exactly as designed.
from odoo import fields, models


class MrpUnbuild(models.Model):
    _inherit = "mrp.unbuild"

    mcc_original_labor_cost = fields.Monetary(
        string="Original Consumed Labor Cost", compute="_compute_mcc_unbuild_cost",
        currency_field="mcc_currency_id",
    )
    mcc_returned_material_value = fields.Monetary(
        string="Returned Material Valuation", compute="_compute_mcc_unbuild_cost",
        currency_field="mcc_currency_id",
    )
    mcc_currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", readonly=True,
    )

    def _compute_mcc_unbuild_cost(self):
        for unbuild in self:
            mo = unbuild.mo_id
            unbuild.mcc_original_labor_cost = (
                sum(mo.workorder_ids.mapped("mcc_actual_labor_cost")) if mo else 0.0
            )
            # Odoo 19 files ALL the unbuild's moves under
            # produce_line_ids — including the finished product's
            # own move INTO production.  The genuine returns are
            # the moves that land back in an internal (stock)
            # location; the finished product heads to production.
            return_moves = unbuild.produce_line_ids.filtered(
                lambda m: m.state == "done"
                and m.location_dest_id.usage == "internal")
            unbuild.mcc_returned_material_value = sum(
                return_moves.mapped("value"))

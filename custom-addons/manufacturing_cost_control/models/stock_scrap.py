# -*- coding: utf-8 -*-
# Part of Manufacturing Cost Control (maintained OdooESY fork, 19.0.1.1.0).
# Odoo 19 BUG FIXES vs the shipped source: (1) Odoo 19's
# ``stock.scrap`` has NO ``move_id`` field — its moves live in
# ``move_ids`` (One2many via stock.move.scrap_id); the original
# defensive getattr(..., "move_id", False) silently stayed False
# forever, so the scrap valuation was permanently 0.0.  (2) Odoo 19
# has no ``stock.valuation.layer`` model — valuation lives on
# ``stock.move.value``.  The compute now sums the valuation of the
# scrap's own done moves — the authoritative source.
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class StockScrap(models.Model):
    _inherit = "stock.scrap"

    mcc_production_id = fields.Many2one(
        "mrp.production", string="Related Manufacturing Order",
        help="Optional analytical link to the manufacturing order that caused this scrap.",
    )
    mcc_scrap_valuation = fields.Monetary(
        string="Scrap Stock Valuation", compute="_compute_mcc_scrap_valuation",
        currency_field="mcc_currency_id",
    )
    mcc_currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", readonly=True,
    )
    mcc_account_move_id = fields.Many2one(
        "account.move", string="Scrap Journal Entry",
        compute="_compute_mcc_account_move",
        help="Journal entry posted for this scrap (inventory loss), "
             "when the product category is valued in real time.",
    )

    @api.depends("move_ids.account_move_id")
    def _compute_mcc_account_move(self):
        for scrap in self:
            moves = scrap.move_ids.mapped("account_move_id")
            scrap.mcc_account_move_id = moves[:1]

    def _mcc_check_reason(self):
        # Item 7: a scrap without a reason is untracked shrinkage.
        for scrap in self:
            if scrap.state != "done" and not scrap.scrap_reason_tag_ids:
                raise UserError(_(
                    "Scrap reason is required: choose at least one "
                    "scrap reason (for example Damaged, Expired or "
                    "Manufacturing waste) before validating %(name)s.",
                    name=scrap.name or scrap.product_id.display_name))

    def action_validate(self):
        self._mcc_check_reason()
        return super().action_validate()

    def do_scrap(self):
        self._mcc_check_reason()
        return super().do_scrap()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("production_id") and not vals.get(
                    "mcc_production_id"):
                vals["mcc_production_id"] = vals["production_id"]
        return super().create(vals_list)

    def write(self, vals):
        if vals.get("production_id") and not vals.get(
                "mcc_production_id"):
            vals = dict(vals, mcc_production_id=vals["production_id"])
        return super().write(vals)

    @api.depends("move_ids.value", "move_ids.state")
    def _compute_mcc_scrap_valuation(self):
        for scrap in self:
            moves = scrap.move_ids.filtered(lambda m: m.state == "done")
            scrap.mcc_scrap_valuation = abs(sum(moves.mapped("value")))

# -*- coding: utf-8 -*-
from odoo import models


class PoultryStockHelper(models.AbstractModel):
    """Shared stock plumbing for the farm module.

    Feed, medicines and vaccines leave the company's warehouse stock to the
    virtual «Farm Consumption» location (usage='production'); eggs enter
    stock from the virtual «Farm Production» location — the same pattern
    manufacturing uses, without depending on mrp.  Moves are forced done:
    a worker's daily entry must never be blocked by a stock shortage
    (negative stock is the honest signal that purchasing lagged behind).
    """
    _name = 'poultry.stock.helper'
    _description = 'Poultry Stock Helper'

    def _farm_warehouse(self, company):
        """The farm warehouse: the one configured in the poultry
        settings first, else the first warehouse of the company."""
        params = self.env['ir.config_parameter'].sudo()
        warehouse_id = params.get_param('poultry_farm.warehouse_id')
        if warehouse_id:
            warehouse = self.env['stock.warehouse'].browse(
                int(warehouse_id))
            if warehouse.exists() \
                    and warehouse.company_id.id == company.id:
                return warehouse
        return self.env['stock.warehouse'].search(
            [('company_id', '=', company.id)], limit=1)

    def _farm_warehouse_for(self, warehouse, company):
        """The warehouse for one house / flock: its own warehouse when
        set, else the farm warehouse above."""
        if warehouse:
            return warehouse
        return self._farm_warehouse(company)

    def _farm_showroom_location(self):
        """The showroom location configured in the poultry settings
        (empty recordset when not configured)."""
        params = self.env['ir.config_parameter'].sudo()
        location_id = params.get_param(
            'poultry_farm.showroom_location_id')
        if location_id:
            location = self.env['stock.location'].browse(int(location_id))
            if location.exists():
                return location
        return self.env['stock.location']

    def _farm_consumption_location(self):
        return self.env.ref('poultry_farm.stock_location_consumption')

    def _farm_production_location(self):
        return self.env.ref('poultry_farm.stock_location_production')

    def _farm_do_move(self, product, qty, uom, src, dest, origin, company):
        """Create a stock move and force it done. Returns the move."""
        if not qty:
            return self.env['stock.move']
        move = self.env['stock.move'].create({
            'product_id': product.id,
            'product_uom_qty': qty,
            'product_uom': uom.id,
            'location_id': src.id,
            'location_dest_id': dest.id,
            'company_id': company.id,
            'origin': origin,
            'state': 'confirmed',
        })
        # Odoo 19: _action_done skips moves that are not picked.
        move.quantity = qty
        move.picked = True
        move._action_done()
        return move

    def _farm_reverse_move(self, move, origin):
        """Reverse a done farm move (used when a log line is removed or
        corrected) by moving the same quantity back."""
        if not move or move.state != 'done':
            return self.env['stock.move']
        return self._farm_do_move(
            move.product_id, move.quantity, move.product_uom,
            move.location_dest_id, move.location_id, origin,
            move.company_id)

# -*- coding: utf-8 -*-
import datetime

from odoo import api, fields, models


class StockMoveLine(models.Model):
    _inherit = 'stock.move.line'

    supermarket_expiry_required = fields.Boolean(
        string='Expiry Date Required',
        compute='_compute_supermarket_expiry_required',
        help='True when the product is marked as having an expiry '
             'date (supermarket flag or core "Use Expiration '
             'Date"): on a supplier receipt the lot and its '
             'expiration date must be entered before validating.')

    @api.depends('product_id.product_tmpl_id.supermarket_has_expiry',
                 'product_id.use_expiration_date')
    def _compute_supermarket_expiry_required(self):
        for line in self:
            tmpl = line.product_id.product_tmpl_id
            line.supermarket_expiry_required = bool(
                tmpl.supermarket_has_expiry
                or line.product_id.use_expiration_date)

    @api.depends('product_id', 'lot_id.expiration_date',
                 'picking_id.scheduled_date', 'quant_id',
                 'product_id.product_tmpl_id.supermarket_has_expiry',
                 'picking_id.picking_type_id.code')
    def _compute_expiration_date(self):
        """Core product_expiry auto-fills the expiration date with
        scheduled date + product expiration_time (today when that is
        0), so the field looks filled without anyone entering the
        real expiry printed on the goods. On an incoming receipt of
        an expiry-flagged product, keep whatever the user entered
        (empty until they do) so the required check is real; every
        other case keeps the core behaviour exactly."""
        for move_line in self:
            if lot_id := move_line.quant_id.lot_id or move_line.lot_id:
                move_line.expiration_date = lot_id.expiration_date
            elif move_line.picking_type_use_create_lots:
                if not move_line.product_id.use_expiration_date:
                    move_line.expiration_date = False
                elif (move_line.picking_code == 'incoming'
                        and move_line.supermarket_expiry_required):
                    # Preserve the user-entered value (may be empty);
                    # assigning it back marks the compute done
                    # without inventing a date.
                    move_line.expiration_date = \
                        move_line.expiration_date
                elif not move_line.expiration_date:
                    from_date = move_line.picking_id.scheduled_date \
                        or fields.Datetime.today()
                    move_line.expiration_date = from_date + \
                        datetime.timedelta(
                            days=move_line.product_id.expiration_time)

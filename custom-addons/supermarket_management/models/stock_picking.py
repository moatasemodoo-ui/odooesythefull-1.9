# -*- coding: utf-8 -*-
from odoo import _, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = 'stock.picking'

    def button_validate(self):
        self._check_supermarket_expiry_required()
        return super().button_validate()

    def _check_supermarket_expiry_required(self):
        """Block supplier receipts of expiry-flagged products until
        every received line carries a lot and an expiration date.

        A product is flagged when either the supermarket
        "Has Expiry Date" tick or the core "Use Expiration Date"
        tick is set. On a normal receipt the lot is typed as
        lot_name and only created during validation, so lot_name +
        the expiration date entered on the line (which core stores
        onto the new lot) satisfies the check, as does an existing
        lot carrying a date. Only incoming pickings are checked,
        and only lines actually being received (quantity > 0);
        every other picking and product is left untouched.
        """
        for picking in self:
            if picking.picking_type_id.code != 'incoming':
                continue
            missing = set()
            for line in picking.move_line_ids:
                if not line.quantity:
                    continue
                if not line.supermarket_expiry_required:
                    continue
                has_lot = bool(line.lot_id or line.lot_name)
                expiry = line.expiration_date or (
                    line.lot_id.expiration_date if line.lot_id
                    else False)
                if not has_lot or not expiry:
                    missing.add(line.product_id.display_name)
            if missing:
                raise UserError(_(
                    'Receiving is blocked: the following products '
                    'are marked as having an expiry date, but the '
                    'lot or its expiration date was not entered: '
                    '%s. Open the detailed operations, enter the '
                    'lot and the expiration date, then validate '
                    'again.'
                ) % ', '.join(sorted(missing)))

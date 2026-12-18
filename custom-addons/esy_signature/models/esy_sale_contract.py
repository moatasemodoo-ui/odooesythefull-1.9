# -*- coding: utf-8 -*-
"""Backend signing for general sales contracts.

Unlike ``sale.order``, ``esy.sale.contract`` has no core signature
fields, so this file adds its own: ``esy_signature`` (Image, same
shape as the core sale-order signature), ``esy_signed_by`` and
``esy_signed_on``, plus the same signed / unsigned state and buttons
as on sale orders.
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EsySaleContract(models.Model):
    _inherit = 'esy.sale.contract'

    esy_signature = fields.Image(
        string='Signature', copy=False, attachment=True,
        max_width=1024, max_height=1024)
    esy_signed_by = fields.Char(string='Signed By', copy=False)
    esy_signed_on = fields.Datetime(string='Signed On', copy=False)
    esy_signature_state = fields.Selection([
        ('unsigned', 'Unsigned'),
        ('signed', 'Signed'),
    ], string='Signature State', compute='_compute_esy_signature_state',
        store=True)

    @api.depends('esy_signature')
    def _compute_esy_signature_state(self):
        for contract in self:
            contract.esy_signature_state = (
                'signed' if contract.esy_signature else 'unsigned')

    def action_confirm_esy_signature(self):
        """Confirm the drawn/loaded signature on this contract."""
        self.ensure_one()
        if self.state == 'cancelled':
            raise UserError(_('A cancelled contract cannot be signed.'))
        if not self.esy_signature:
            raise UserError(
                _('Draw or load a signature first, then confirm it.'))
        vals = {}
        if not self.esy_signed_by:
            vals['esy_signed_by'] = self.partner_id.name
        if not self.esy_signed_on:
            vals['esy_signed_on'] = fields.Datetime.now()
        if vals:
            self.write(vals)

    def action_clear_esy_signature(self):
        """Clear the signature. Only while draft: an active contract
        keeps its signature as proof of what the customer signed."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_(
                'Only a draft contract can have its signature cleared. '
                'An active contract keeps its signature as proof.'))
        self.write({'esy_signature': False, 'esy_signed_by': False,
                    'esy_signed_on': False})

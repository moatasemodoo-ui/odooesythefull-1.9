# -*- coding: utf-8 -*-
"""Backend signing for sale orders.

Odoo 19 Community ``sale.order`` already stores ``signature`` (Image),
``signed_by`` and ``signed_on`` (filled by the customer portal). This
file adds NO new storage fields: only a computed signed / unsigned
state and two buttons so staff can capture and confirm a signature
in the office, on the order form, using the core ``signature`` widget.
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    esy_signature_state = fields.Selection([
        ('unsigned', 'Unsigned'),
        ('signed', 'Signed'),
    ], string='Signature State', compute='_compute_esy_signature_state',
        store=True)

    @api.depends('signature')
    def _compute_esy_signature_state(self):
        for order in self:
            order.esy_signature_state = (
                'signed' if order.signature else 'unsigned')

    def action_confirm_esy_signature(self):
        """Confirm the drawn/loaded signature on this order."""
        self.ensure_one()
        if self.state == 'cancel':
            raise UserError(_('A cancelled order cannot be signed.'))
        if not self.signature:
            raise UserError(
                _('Draw or load a signature first, then confirm it.'))
        vals = {}
        if not self.signed_by:
            vals['signed_by'] = self.partner_id.name
        if not self.signed_on:
            vals['signed_on'] = fields.Datetime.now()
        if vals:
            self.write(vals)

    def action_clear_esy_signature(self):
        """Clear the signature. Only while draft/sent: a confirmed order
        keeps its signature as proof of what the customer signed."""
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError(_(
                'Only a draft or sent order can have its signature '
                'cleared. A confirmed order keeps its signature as proof.'))
        self.write({'signature': False, 'signed_by': False,
                    'signed_on': False})

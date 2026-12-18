# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PoultryShowroomTransfer(models.Model):
    """Move live birds from the farm (house / flock) to the showroom.

    The birds leave the flock — the flock's bird count drops by the
    transferred count — and the same weight enters the showroom stock
    as the showroom live-bird product, so it can be sold through the
    point of sale.  This is NOT a sale: no customer, no invoice, no
    revenue.  The direct-sale wizard is untouched and stays the only
    direct-sale path.
    """
    _name = 'poultry.showroom.transfer'
    _description = 'Farm to Showroom Transfer'
    _order = 'date desc, id desc'

    name = fields.Char('Reference', readonly=True, copy=False,
                       default=lambda self: _('New'))
    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, ondelete='cascade')
    house_id = fields.Many2one(
        'poultry.house', string='House', related='flock_id.house_id',
        store=True, readonly=True)
    company_id = fields.Many2one(
        'res.company', string='Company', related='flock_id.company_id',
        store=True, readonly=True)
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse',
        related='flock_id.warehouse_id', store=True, readonly=True)
    product_id = fields.Many2one(
        'product.product', string='Product', required=True,
        domain="[('is_poultry_product', '=', True), "
               "('poultry_purpose', '=', 'sale')]",
        default=lambda self: self._default_showroom_product())
    count = fields.Integer('Birds', required=True)
    weight_kg = fields.Float('Weight (kg)', required=True)
    showroom_location_id = fields.Many2one(
        'stock.location', string='Showroom',
        domain=[('usage', '=', 'internal')],
        default=lambda self: self._default_showroom_location())
    date = fields.Date('Date', required=True,
                       default=fields.Date.context_today)
    state = fields.Selection(
        [('draft', 'Draft'), ('done', 'Done')],
        string='Status', default='draft', required=True)
    move_id = fields.Many2one('stock.move', string='Stock Move',
                              readonly=True, copy=False)
    note = fields.Text('Notes')

    def _default_showroom_product(self):
        template = self.env.ref(
            'poultry_farm.product_live_broiler_showroom',
            raise_if_not_found=False)
        return template.product_variant_id if template else template

    def _default_showroom_location(self):
        return self.env['poultry.stock.helper']._farm_showroom_location()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'poultry.showroom.transfer') or _('New')
        return super().create(vals_list)

    def action_confirm(self):
        helper = self.env['poultry.stock.helper']
        for transfer in self:
            if transfer.state == 'done':
                continue
            flock = transfer.flock_id
            if transfer.count <= 0 or transfer.weight_kg <= 0:
                raise UserError(
                    _('Enter the number of birds and the weight.'))
            if transfer.count > flock.current_birds:
                raise UserError(
                    _('You cannot transfer %s birds: only %s birds remain '
                      'in the flock.', transfer.count, flock.current_birds))
            if not transfer.warehouse_id:
                raise UserError(
                    _('The flock has no warehouse. Set the warehouse on '
                      'the flock or on its house first.'))
            if not transfer.showroom_location_id:
                raise UserError(
                    _('Set the showroom location in the poultry settings '
                      'first.'))
            move = helper._farm_do_move(
                transfer.product_id, transfer.weight_kg,
                transfer.product_id.uom_id,
                transfer.warehouse_id.lot_stock_id,
                transfer.showroom_location_id,
                _('Showroom: %s', flock.name), transfer.company_id)
            transfer.write({'move_id': move.id, 'state': 'done'})
        return True

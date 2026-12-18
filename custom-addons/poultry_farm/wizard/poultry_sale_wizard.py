# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PoultrySaleWizard(models.TransientModel):
    _name = 'poultry.sale.wizard'
    _description = 'Sell Live Birds Wizard'

    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, readonly=True)
    partner_id = fields.Many2one('res.partner', string='Customer',
                                 required=True)
    date = fields.Date('Date', required=True,
                       default=fields.Date.context_today)
    count = fields.Integer('Birds to Sell', required=True)
    weight_mode = fields.Selection(
        [('total', 'Total Weight'), ('avg', 'Average Weight per Bird')],
        string='Weight Entry', default='total', required=True)
    total_weight_kg = fields.Float('Total Weight (kg)')
    avg_weight_kg = fields.Float('Average Weight (kg)')
    weight_kg = fields.Float('Weight (kg)', compute='_compute_weight')
    price_per_kg = fields.Float('Price per kg', required=True)
    amount = fields.Float('Amount', compute='_compute_weight')
    note = fields.Char('Notes')

    @api.depends('weight_mode', 'total_weight_kg', 'avg_weight_kg',
                 'count', 'price_per_kg')
    def _compute_weight(self):
        for wiz in self:
            if wiz.weight_mode == 'avg':
                wiz.weight_kg = wiz.count * wiz.avg_weight_kg
            else:
                wiz.weight_kg = wiz.total_weight_kg
            wiz.amount = wiz.weight_kg * wiz.price_per_kg

    def action_confirm_sale(self):
        self.ensure_one()
        flock = self.flock_id
        if flock.state == 'closed':
            raise UserError(_('This flock is closed.'))
        if self.count <= 0:
            raise UserError(_('Enter the number of birds to sell.'))
        if self.count > flock.current_birds:
            raise UserError(
                _('You cannot sell %s birds: only %s birds remain in '
                  'the flock.', self.count, flock.current_birds))
        if self.weight_kg <= 0:
            raise UserError(_('Enter the sale weight.'))
        template = self.env.ref(
            'poultry_farm.product_live_broiler', raise_if_not_found=False)
        if not template:
            raise UserError(_('Live broiler product is missing.'))
        product = template.product_variant_id
        kg = self.env.ref('uom.product_uom_kgm')
        order = self.env['sale.order'].create({
            'partner_id': self.partner_id.id,
            'company_id': flock.company_id.id,
            'date_order': fields.Datetime.now(),
            'origin': flock.name,
            'order_line': [(0, 0, {
                'product_id': product.id,
                'name': _('%s — %s birds (flock %s)',
                          product.display_name, self.count, flock.name),
                'product_uom_qty': self.weight_kg,
                'product_uom_id': kg.id,
                'price_unit': self.price_per_kg,
            })],
        })
        order.action_confirm()
        self.env['poultry.flock.sale'].create({
            'flock_id': flock.id,
            'date': self.date,
            'partner_id': self.partner_id.id,
            'count': self.count,
            'weight_kg': self.weight_kg,
            'price_per_kg': self.price_per_kg,
            'sale_order_id': order.id,
            'note': self.note,
        })
        if flock.state == 'growing':
            flock.state = 'selling'
        return {
            'type': 'ir.actions.act_window',
            'name': _('Sale Order'),
            'res_model': 'sale.order',
            'view_mode': 'form',
            'res_id': order.id,
        }

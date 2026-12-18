# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PoultryHouse(models.Model):
    _name = 'poultry.house'
    _description = 'Poultry House'
    _order = 'name'

    name = fields.Char('Name', required=True)
    code = fields.Char('Code')
    house_type = fields.Selection(
        [('broiler', 'Broiler'), ('layer', 'Layer')],
        string='House Type', required=True, default='broiler')
    capacity = fields.Integer('Capacity (birds)')
    area_m2 = fields.Float('Area (m²)')
    state = fields.Selection(
        [('empty', 'Empty'), ('occupied', 'Occupied'),
         ('cleaning', 'Cleaning / Disinfection')],
        string='Status', default='empty', required=True,
        help='Set automatically when a flock is placed or closed; '
             'can also be changed manually.')
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse',
        domain="[('company_id', '=', company_id)]",
        help='المستودع الذي يسحب منه هذا العنبر العلف والأدوية. الدفعات المسكَنة في هذا العنبر ترثه.')
    flock_ids = fields.One2many('poultry.flock', 'house_id', string='Flocks')
    current_flock_id = fields.Many2one(
        'poultry.flock', string='Current Flock',
        compute='_compute_current_flock')
    current_birds = fields.Integer(
        'Birds Now', compute='_compute_current_flock')
    active = fields.Boolean(default=True)
    note = fields.Text('Notes')

    @api.depends('flock_ids.state', 'flock_ids.current_birds')
    def _compute_current_flock(self):
        for house in self:
            current = house.flock_ids.filtered(
                lambda f: f.state in ('growing', 'selling'))[:1]
            house.current_flock_id = current
            house.current_birds = current.current_birds if current else 0

    def action_set_empty(self):
        self.write({'state': 'empty'})

    def action_set_cleaning(self):
        self.write({'state': 'cleaning'})

    def action_view_flocks(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'Flocks',
            'res_model': 'poultry.flock',
            'view_mode': 'list,form',
            'domain': [('house_id', '=', self.id)],
            'context': {'default_house_id': self.id},
        }

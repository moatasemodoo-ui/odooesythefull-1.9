# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError

ROUTE_SELECTION = [
    ('drinking_water', 'Drinking Water'),
    ('spray', 'Spray'),
    ('eye_drop', 'Eye Drop'),
    ('injection', 'Injection'),
    ('wing_web', 'Wing Web'),
    ('feed', 'In Feed'),
    ('hatchery', 'At Hatchery'),
    ('other', 'Other'),
]


class PoultryVaccinationProgram(models.Model):
    _name = 'poultry.vaccination.program'
    _description = 'Vaccination Program'
    _order = 'flock_type, name'

    name = fields.Char('Program Name', required=True)
    flock_type = fields.Selection(
        [('broiler', 'Broiler'), ('layer', 'Layer')],
        string='Flock Type', required=True, default='broiler')
    company_id = fields.Many2one(
        'res.company', string='Company',
        default=lambda self: self.env.company,
        help='Leave empty in the form to share the template; seeded '
             'templates are shared across companies.')
    line_ids = fields.One2many(
        'poultry.vaccination.program.line', 'program_id',
        string='Schedule Lines')
    active = fields.Boolean(default=True)
    note = fields.Text('Notes')


class PoultryVaccinationProgramLine(models.Model):
    _name = 'poultry.vaccination.program.line'
    _description = 'Vaccination Program Line'
    _order = 'age_days, id'

    program_id = fields.Many2one(
        'poultry.vaccination.program', string='Program', required=True,
        ondelete='cascade')
    age_days = fields.Integer('Age (days)', required=True)
    vaccine_name = fields.Char('Vaccine', required=True)
    product_id = fields.Many2one(
        'product.product', string='Stock Product',
        domain="[('is_poultry_product', '=', True), "
               "('poultry_purpose', '=', 'consumption')]",
        help='Optional stock item deducted when the event is done.')
    route = fields.Selection(ROUTE_SELECTION, string='Route',
                             default='drinking_water')
    note = fields.Char('Notes')


class PoultryVaccinationEvent(models.Model):
    _name = 'poultry.vaccination.event'
    _description = 'Vaccination Event'
    _order = 'due_date, id'

    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', related='flock_id.company_id',
        store=True, readonly=True)
    house_id = fields.Many2one(
        'poultry.house', string='House', related='flock_id.house_id',
        store=True, readonly=True)
    program_id = fields.Many2one(
        'poultry.vaccination.program', string='Program')
    age_days = fields.Integer('Age (days)', required=True)
    vaccine_name = fields.Char('Vaccine', required=True)
    product_id = fields.Many2one(
        'product.product', string='Stock Product',
        domain="[('is_poultry_product', '=', True), "
               "('poultry_purpose', '=', 'consumption')]")
    route = fields.Selection(ROUTE_SELECTION, string='Route',
                             default='drinking_water')
    due_date = fields.Date('Due Date', required=True)
    state = fields.Selection(
        [('pending', 'Pending'), ('done', 'Done'), ('skipped', 'Skipped')],
        string='Status', default='pending', required=True)
    is_overdue = fields.Boolean('Overdue', compute='_compute_is_overdue')
    done_date = fields.Date('Actual Date')
    dose_qty = fields.Float(
        'Doses', default=0.0,
        help='Quantity issued from stock when marked done, in the '
             'product unit (defaults to the number of birds).')
    uom_id = fields.Many2one('uom.uom', string='Unit')
    cost = fields.Float('Cost', readonly=True)
    move_id = fields.Many2one('stock.move', string='Stock Move',
                              readonly=True, copy=False)
    note = fields.Char('Notes')

    @api.depends('due_date', 'state')
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for event in self:
            event.is_overdue = (event.state == 'pending'
                                and event.due_date
                                and event.due_date < today)

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.uom_id = self.product_id.uom_id

    def action_mark_done(self):
        helper = self.env['poultry.stock.helper']
        for event in self:
            if event.state == 'done':
                continue
            if event.product_id and event.dose_qty:
                warehouse = helper._farm_warehouse_for(
                    event.flock_id.warehouse_id, event.company_id)
                if not warehouse:
                    raise UserError(
                        _('No warehouse found for this company.'))
                uom = event.uom_id or event.product_id.uom_id
                move = helper._farm_do_move(
                    event.product_id, event.dose_qty, uom,
                    warehouse.lot_stock_id,
                    helper._farm_consumption_location(),
                    _('Vaccination: %s', event.flock_id.name),
                    event.company_id)
                event.move_id = move
                qty_product_uom = uom._compute_quantity(
                    event.dose_qty, event.product_id.uom_id)
                event.cost = qty_product_uom * (
                    event.product_id.standard_price or 0.0)
            event.write({'state': 'done',
                         'done_date': event.done_date
                         or fields.Date.context_today(event)})

    def action_skip(self):
        self.write({'state': 'skipped'})

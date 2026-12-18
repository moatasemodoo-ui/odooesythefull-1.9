from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class RealEstateUnit(models.Model):
    _name = 'real.estate.unit'
    _description = 'Real Estate Unit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'project_id, building, floor, name'

    name = fields.Char(required=True, tracking=True)
    project_id = fields.Many2one('construction.project', required=True, ondelete='cascade', index=True, tracking=True)
    company_id = fields.Many2one(related='project_id.company_id', store=True, readonly=True, index=True)
    currency_id = fields.Many2one(related='project_id.currency_id', store=True, readonly=True)
    building = fields.Char()
    floor = fields.Char()
    unit_type_id = fields.Many2one('real.estate.unit.type', required=True, tracking=True, ondelete='restrict')
    state = fields.Selection([
        ('draft', 'Draft'), ('available', 'Available'), ('reserved', 'Reserved'),
        ('sold', 'Sold'), ('rented', 'Rented'), ('maintenance', 'Maintenance'),
    ], required=True, default='available', tracking=True)
    area = fields.Float(string='Area (m²)')
    bedrooms = fields.Integer()
    bathrooms = fields.Integer()
    sale_price = fields.Monetary(currency_field='currency_id', tracking=True)
    monthly_rent = fields.Monetary(currency_field='currency_id', tracking=True)
    partner_id = fields.Many2one('res.partner', string='Current Customer / Tenant', tracking=True)
    contract_ids = fields.One2many('real.estate.contract', 'unit_id', string='Contracts')
    contract_count = fields.Integer(compute='_compute_contract_count')
    notes = fields.Html()
    active = fields.Boolean(default=True)

    _unit_name_project_unique = models.Constraint(
        'unique(project_id, name)',
        'Unit name must be unique within a project.',
    )

    @api.depends('contract_ids')
    def _compute_contract_count(self):
        for unit in self:
            unit.contract_count = len(unit.contract_ids)

    @api.constrains('area', 'sale_price', 'monthly_rent')
    def _check_non_negative_values(self):
        for unit in self:
            if unit.area < 0 or unit.sale_price < 0 or unit.monthly_rent < 0:
                raise ValidationError(_('Area and prices cannot be negative.'))

    def action_make_available(self):
        self.write({'state': 'available', 'partner_id': False})

    def action_view_contracts(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Unit Contracts'),
            'res_model': 'real.estate.contract', 'view_mode': 'list,form',
            'domain': [('unit_id', '=', self.id)], 'context': {'default_unit_id': self.id},
        }

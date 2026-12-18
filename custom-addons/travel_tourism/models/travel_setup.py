from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class TravelServiceType(models.Model):
    _name = 'travel.service.type'
    _description = 'Travel Service Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    service_kind = fields.Selection([
        ('air', 'Air Ticket'), ('hotel', 'Hotel'), ('visa', 'Visa'),
        ('tour', 'Tour Package'), ('transport', 'Transport'),
        ('insurance', 'Travel Insurance'), ('other', 'Other'),
    ], required=True, default='other')
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _travel_service_code_company_uniq = models.Constraint(
        'unique(code, company_id)',
        'Service code must be unique per company.',
    )


class TravelDestination(models.Model):
    _name = 'travel.destination'
    _description = 'Travel Destination'
    _order = 'country_id, city, name'

    name = fields.Char(required=True, translate=True)
    city = fields.Char(translate=True)
    country_id = fields.Many2one('res.country', required=True, ondelete='restrict')
    airport_code = fields.Char(string='Main Airport Code')
    timezone = fields.Char()
    active = fields.Boolean(default=True)
    notes = fields.Text(translate=True)

    _travel_destination_unique = models.Constraint(
        'unique(name, city, country_id)',
        'This destination already exists.',
    )


class TravelBookingSource(models.Model):
    _name = 'travel.booking.source'
    _description = 'Travel Booking Source'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)


class TravelTourPackage(models.Model):
    _name = 'travel.tour.package'
    _description = 'Travel Tour Package'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'start_date desc, name'

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(default='New', readonly=True, copy=False, index=True)
    active = fields.Boolean(default=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('published', 'Published'), ('full', 'Fully Booked'), ('closed', 'Closed'),
    ], default='draft', required=True, tracking=True)
    destination_id = fields.Many2one('travel.destination', required=True, ondelete='restrict')
    start_date = fields.Date(required=True)
    end_date = fields.Date(required=True)
    duration_days = fields.Integer(compute='_compute_duration_days', store=True)
    capacity = fields.Integer(default=20)
    booked_seats = fields.Integer(compute='_compute_booked_seats')
    seats_available = fields.Integer(compute='_compute_booked_seats')
    supplier_id = fields.Many2one('res.partner', string='Local Operator', domain=[('supplier_rank', '>', 0)])
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    price_per_adult = fields.Monetary(currency_field='currency_id', required=True)
    price_per_child = fields.Monetary(currency_field='currency_id')
    includes = fields.Html(translate=True)
    excludes = fields.Html(translate=True)
    cancellation_terms = fields.Html(translate=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    booking_ids = fields.One2many('travel.booking', 'package_id')
    notes = fields.Text()

    @api.depends('start_date', 'end_date')
    def _compute_duration_days(self):
        for package in self:
            package.duration_days = (package.end_date - package.start_date).days + 1 if package.start_date and package.end_date else 0

    @api.depends('booking_ids.state', 'booking_ids.adult_count', 'booking_ids.child_count')
    def _compute_booked_seats(self):
        for package in self:
            confirmed = package.booking_ids.filtered(lambda booking: booking.state not in ('draft', 'quote', 'cancelled'))
            package.booked_seats = sum(confirmed.mapped('adult_count')) + sum(confirmed.mapped('child_count'))
            package.seats_available = max(package.capacity - package.booked_seats, 0)

    @api.constrains('start_date', 'end_date', 'capacity')
    def _check_package_dates(self):
        for package in self:
            if package.start_date and package.end_date and package.end_date < package.start_date:
                raise ValidationError(_('The package end date must be on or after the start date.'))
            if package.capacity < 0:
                raise ValidationError(_('Capacity cannot be negative.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('code', 'New') == 'New':
                vals['code'] = self.env['ir.sequence'].next_by_code('travel.tour.package') or 'New'
        return super().create(vals_list)

    def action_publish(self):
        self.write({'state': 'published'})

    def action_close(self):
        self.write({'state': 'closed'})

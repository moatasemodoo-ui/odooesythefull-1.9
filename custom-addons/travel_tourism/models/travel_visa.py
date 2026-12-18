from odoo import api, fields, models, _
from odoo.exceptions import ValidationError
from dateutil.relativedelta import relativedelta


class TravelVisaApplication(models.Model):
    _name = 'travel.visa.application'
    _description = 'Travel Visa Application'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'appointment_date, expiry_date, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    booking_id = fields.Many2one('travel.booking', ondelete='set null', index=True, tracking=True)
    traveler_id = fields.Many2one('travel.booking.traveler', required=True, ondelete='restrict', tracking=True)
    customer_id = fields.Many2one(related='booking_id.partner_id', store=True, readonly=True)
    country_id = fields.Many2one('res.country', required=True, ondelete='restrict', tracking=True)
    visa_type = fields.Selection([
        ('tourist', 'Tourist'), ('business', 'Business'), ('transit', 'Transit'),
        ('student', 'Student'), ('work', 'Work'), ('medical', 'Medical'), ('other', 'Other'),
    ], required=True, default='tourist')
    application_number = fields.Char(copy=False, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('documents', 'Documents Review'), ('submitted', 'Submitted'),
        ('appointment', 'Appointment Booked'), ('approved', 'Approved'),
        ('rejected', 'Rejected'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, index=True)
    assigned_user_id = fields.Many2one('res.users', default=lambda self: self.env.user)
    application_date = fields.Date(default=fields.Date.context_today)
    appointment_date = fields.Date(tracking=True)
    issue_date = fields.Date()
    expiry_date = fields.Date(tracking=True, index=True)
    fee = fields.Monetary(currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    paid = fields.Boolean()
    rejection_reason = fields.Text()
    attachment_ids = fields.Many2many('ir.attachment', 'travel_visa_attachment_rel', 'visa_id', 'attachment_id', string='Application Documents')
    notes = fields.Html()
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('travel.visa.application') or 'New'
        return super().create(vals_list)

    @api.constrains('issue_date', 'expiry_date')
    def _check_visa_dates(self):
        for visa in self:
            if visa.issue_date and visa.expiry_date and visa.expiry_date < visa.issue_date:
                raise ValidationError(_('Visa expiry date must be on or after its issue date.'))

    def action_submit(self):
        self.write({'state': 'submitted'})

    def action_book_appointment(self):
        self.write({'state': 'appointment'})

    def action_approve(self):
        for visa in self:
            if not visa.issue_date or not visa.expiry_date:
                raise ValidationError(_('Enter the visa issue and expiry dates before approval.'))
            visa.state = 'approved'

    def action_reject(self):
        self.write({'state': 'rejected'})

    @api.model
    def dashboard_expiring_count(self):
        today = fields.Date.context_today(self)
        days = int(self.env['ir.config_parameter'].sudo().get_param('travel_tourism.remind_visa_expiry_days', '30') or 0)
        cutoff = today + relativedelta(days=days)
        return self.search_count([('expiry_date', '>=', today), ('expiry_date', '<=', cutoff), ('state', '=', 'approved')])

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ConstructionGuaranteeLetter(models.Model):
    _name = 'construction.guarantee.letter'
    _description = 'Construction Guarantee Letter'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date asc, id desc'

    name = fields.Char(string='Reference', required=True, copy=False, default='New', tracking=True, index=True)
    direction = fields.Selection([('outgoing', 'Issued by Our Company'), ('incoming', 'Received from Supplier')], required=True, default='outgoing', tracking=True)
    guarantee_type = fields.Selection([('bid', 'Bid Bond'), ('performance', 'Performance Bond'), ('advance', 'Advance Payment Guarantee'), ('retention', 'Retention Guarantee'), ('other', 'Other')], required=True, default='performance', tracking=True)
    state = fields.Selection([('draft', 'Draft'), ('active', 'Active'), ('released', 'Released')], required=True, default='draft', tracking=True)
    project_id = fields.Many2one('construction.project', tracking=True, ondelete='restrict')
    contract_id = fields.Many2one('real.estate.contract', string='Related Contract', tracking=True, ondelete='restrict')
    partner_id = fields.Many2one('res.partner', string='Beneficiary / Supplier', required=True, tracking=True)
    bank_name = fields.Char(required=True, tracking=True)
    bank_reference = fields.Char(string='Bank Reference', tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    amount = fields.Monetary(required=True, currency_field='currency_id', tracking=True)
    issue_date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    expiry_date = fields.Date(required=True, tracking=True)
    days_remaining = fields.Integer(compute='_compute_days_remaining')
    is_expired = fields.Boolean(compute='_compute_days_remaining')
    notes = fields.Html()

    _guarantee_name_company_unique = models.Constraint(
        'unique(name, company_id)',
        'Guarantee reference must be unique per company.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('construction.guarantee.letter') or 'New'
        return super().create(vals_list)

    @api.depends('expiry_date', 'state')
    def _compute_days_remaining(self):
        today = fields.Date.context_today(self)
        for letter in self:
            letter.days_remaining = (letter.expiry_date - today).days if letter.expiry_date else 0
            letter.is_expired = bool(letter.state == 'active' and letter.expiry_date and letter.expiry_date < today)

    @api.constrains('amount', 'issue_date', 'expiry_date')
    def _check_letter_values(self):
        for letter in self:
            if letter.amount <= 0:
                raise ValidationError(_('Guarantee amount must be greater than zero.'))
            if letter.issue_date and letter.expiry_date and letter.expiry_date < letter.issue_date:
                raise ValidationError(_('Expiry date must be on or after the issue date.'))

    def action_activate(self):
        for letter in self:
            if letter.state != 'draft':
                raise UserError(_('Only draft guarantee letters can be activated.'))
            letter.state = 'active'

    def action_release(self):
        for letter in self:
            if letter.state != 'active':
                raise UserError(_('Only active guarantee letters can be released.'))
            letter.state = 'released'

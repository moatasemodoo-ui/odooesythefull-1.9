from odoo import api, fields, models, _
from odoo.exceptions import AccessError, ValidationError
from dateutil.relativedelta import relativedelta


class InternationalLetterOfCredit(models.Model):
    _name = 'international.purchase.lc'
    _description = 'International Letter of Credit'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True, tracking=True)
    lc_number = fields.Char(string='Bank LC Number', tracking=True)
    issuing_bank_id = fields.Many2one('res.partner', string='Issuing Bank', domain=[('is_company', '=', True)], tracking=True)
    applicant_id = fields.Many2one('res.partner', string='Applicant')
    beneficiary_id = fields.Many2one('res.partner', string='Beneficiary', domain=[('supplier_rank', '>', 0)])
    lc_type = fields.Selection([('documentary', 'Documentary'), ('standby', 'Standby'), ('revolving', 'Revolving')], default='documentary', required=True)
    payment_term = fields.Selection([('sight', 'At Sight'), ('deferred', 'Deferred Payment'), ('acceptance', 'Acceptance'), ('negotiation', 'Negotiation')], default='sight', required=True)
    currency_id = fields.Many2one(related='deal_id.currency_id', store=True)
    amount = fields.Monetary(required=True, currency_field='currency_id', tracking=True)
    tolerance_percent = fields.Float(default=0)
    open_date = fields.Date(tracking=True)
    expiry_date = fields.Date(required=True, tracking=True, index=True)
    latest_shipment_date = fields.Date()
    presentation_days = fields.Integer(default=21)
    swift_reference = fields.Char()
    amendment_count = fields.Integer(compute='_compute_amendment_count')
    state = fields.Selection([
        ('draft', 'Draft'), ('requested', 'Requested'), ('open', 'Open'),
        ('amended', 'Amended'), ('utilized', 'Utilized'), ('expired', 'Expired'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, index=True)
    financial_review_state = fields.Selection([('not_required', 'Not Required'), ('pending', 'Pending Review'), ('approved', 'Approved')], default='not_required', tracking=True)
    bank_charges = fields.Monetary(currency_field='currency_id')
    attachment_ids = fields.Many2many('ir.attachment', 'international_lc_attachment_rel', 'lc_id', 'attachment_id', string='LC and Bank Documents')
    amendment_ids = fields.One2many('international.purchase.lc.amendment', 'lc_id', string='Amendments')
    notes = fields.Html()
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)

    def write(self, vals):
        if vals.get('financial_review_state') == 'approved' and not self.env.user.has_group('international_procurement.group_international_procurement_manager'):
            raise AccessError(_('Only an international procurement manager can approve this financial review.'))
        result = super().write(vals)
        if {'amount', 'deal_id'} & vals.keys() and 'financial_review_state' not in vals:
            threshold = float(self.env['ir.config_parameter'].sudo().get_param('international_procurement.lc_review_threshold', '0') or 0)
            for lc in self.filtered(lambda record: record.financial_review_state == 'approved'):
                company_amount = lc.currency_id._convert(lc.amount, lc.deal_id.company_id.currency_id, lc.deal_id.company_id, fields.Date.context_today(lc))
                new_state = 'pending' if threshold and company_amount >= threshold else 'not_required'
                super(InternationalLetterOfCredit, lc).write({'financial_review_state': new_state})
        return result

    @api.depends('amendment_ids')
    def _compute_amendment_count(self):
        for lc in self:
            lc.amendment_count = len(lc.amendment_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('international.purchase.lc') or 'New'
        return super().create(vals_list)

    @api.constrains('open_date', 'expiry_date', 'latest_shipment_date', 'amount', 'tolerance_percent')
    def _check_lc_values(self):
        for lc in self:
            if lc.open_date and lc.expiry_date < lc.open_date:
                raise ValidationError(_('LC expiry date must be on or after the opening date.'))
            if lc.latest_shipment_date and lc.expiry_date < lc.latest_shipment_date:
                raise ValidationError(_('LC expiry date cannot be before the latest shipment date.'))
            if lc.amount <= 0 or lc.tolerance_percent < 0 or lc.tolerance_percent > 100:
                raise ValidationError(_('Enter a positive LC amount and a tolerance between 0 and 100 percent.'))

    def action_request(self):
        threshold = float(self.env['ir.config_parameter'].sudo().get_param('international_procurement.lc_review_threshold', '0') or 0)
        for lc in self:
            company_amount = lc.currency_id._convert(lc.amount, lc.deal_id.company_id.currency_id, lc.deal_id.company_id, fields.Date.context_today(lc))
            if threshold and company_amount >= threshold and lc.financial_review_state != 'approved':
                if lc.financial_review_state != 'pending':
                    lc.financial_review_state = 'pending'
                    lc.message_post(body=_('Financial review is required before requesting issuance.'))
                return {
                    'type': 'ir.actions.client', 'tag': 'display_notification',
                    'params': {'title': _('Financial Review Required'), 'message': _('A procurement manager must approve this letter of credit before issuance.'), 'type': 'warning', 'sticky': False},
                }
            lc.state = 'requested'

    def action_approve_financial_review(self):
        if not self.env.user.has_group('international_procurement.group_international_procurement_manager'):
            raise AccessError(_('Only an international procurement manager can approve this financial review.'))
        self.write({'financial_review_state': 'approved'})
        for lc in self:
            lc.message_post(body=_('Financial review approved by %s.') % self.env.user.display_name)

    def action_open(self):
        self.write({'state': 'open'})

    def action_mark_utilized(self):
        self.write({'state': 'utilized'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

class InternationalLCAmendment(models.Model):
    _name = 'international.purchase.lc.amendment'
    _description = 'Letter of Credit Amendment'
    _order = 'amendment_date desc, id desc'

    lc_id = fields.Many2one('international.purchase.lc', required=True, ondelete='cascade', index=True)
    amendment_date = fields.Date(required=True, default=fields.Date.context_today)
    amendment_number = fields.Char()
    old_expiry_date = fields.Date()
    new_expiry_date = fields.Date()
    amount_change = fields.Monetary(currency_field='currency_id')
    currency_id = fields.Many2one(related='lc_id.currency_id', store=True)
    bank_fee = fields.Monetary(currency_field='currency_id')
    reason = fields.Text(required=True)
    attachment_ids = fields.Many2many('ir.attachment', 'international_lc_amendment_attachment_rel', 'amendment_id', 'attachment_id', string='Amendment Documents')
    company_id = fields.Many2one(related='lc_id.company_id', store=True, index=True)


class InternationalBankGuarantee(models.Model):
    _name = 'international.purchase.guarantee'
    _description = 'International Bank Guarantee'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'expiry_date, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True, tracking=True)
    guarantee_number = fields.Char(string='Bank Guarantee Number', tracking=True)
    guarantee_type = fields.Selection([
        ('bid', 'Bid / Tender Bond'), ('performance', 'Performance Guarantee'),
        ('advance', 'Advance Payment Guarantee'), ('payment', 'Payment Guarantee'),
        ('warranty', 'Warranty / Maintenance Guarantee'), ('customs', 'Customs Guarantee'), ('other', 'Other'),
    ], required=True, default='performance', tracking=True)
    issuing_bank_id = fields.Many2one('res.partner', string='Issuing Bank', domain=[('is_company', '=', True)], tracking=True)
    beneficiary_id = fields.Many2one('res.partner', string='Beneficiary')
    currency_id = fields.Many2one(related='deal_id.currency_id', store=True)
    amount = fields.Monetary(required=True, currency_field='currency_id', tracking=True)
    issue_date = fields.Date(tracking=True)
    expiry_date = fields.Date(required=True, tracking=True, index=True)
    claim_period_days = fields.Integer(default=30)
    commission = fields.Monetary(currency_field='currency_id')
    state = fields.Selection([
        ('draft', 'Draft'), ('requested', 'Requested'), ('active', 'Active'),
        ('claimed', 'Claimed'), ('released', 'Released'), ('expired', 'Expired'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, index=True)
    attachment_ids = fields.Many2many('ir.attachment', 'international_guarantee_attachment_rel', 'guarantee_id', 'attachment_id', string='Guarantee Documents')
    notes = fields.Html()
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('international.purchase.guarantee') or 'New'
        return super().create(vals_list)

    @api.constrains('issue_date', 'expiry_date', 'amount', 'claim_period_days')
    def _check_guarantee_dates(self):
        for guarantee in self:
            if guarantee.issue_date and guarantee.expiry_date < guarantee.issue_date:
                raise ValidationError(_('Guarantee expiry must be on or after its issue date.'))
            if guarantee.amount <= 0 or guarantee.claim_period_days < 0:
                raise ValidationError(_('Enter a positive guarantee amount and a non-negative claim period.'))

    def action_request(self):
        self.write({'state': 'requested'})

    def action_activate(self):
        self.write({'state': 'active'})

    def action_release(self):
        self.write({'state': 'released'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    @api.model
    def dashboard_expiring_count(self):
        today = fields.Date.context_today(self)
        days = int(self.env['ir.config_parameter'].sudo().get_param('international_procurement.guarantee_reminder_days', '30') or 0)
        cutoff = today + relativedelta(days=days)
        return self.search_count([('expiry_date', '>=', today), ('expiry_date', '<=', cutoff), ('state', '=', 'active')])


class InternationalShipment(models.Model):
    _name = 'international.purchase.shipment'
    _description = 'International Purchase Shipment'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'eta, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True, tracking=True)
    transport_mode = fields.Selection([('sea', 'Sea'), ('air', 'Air'), ('road', 'Road'), ('rail', 'Rail'), ('courier', 'Courier')], required=True, default='sea')
    carrier_id = fields.Many2one('res.partner', string='Carrier / Forwarder', domain=[('supplier_rank', '>', 0)])
    vessel_or_flight = fields.Char()
    booking_reference = fields.Char()
    bill_of_lading = fields.Char(string='Bill of Lading / AWB')
    container_numbers = fields.Char()
    loading_port_id = fields.Many2one('international.port', string='Port of Loading')
    discharge_port_id = fields.Many2one('international.port', string='Port of Discharge')
    etd = fields.Date(string='Estimated Departure')
    eta = fields.Date(string='Estimated Arrival', tracking=True)
    actual_arrival = fields.Date()
    tracking_url = fields.Char()
    customs_declaration = fields.Char()
    customs_broker_id = fields.Many2one('res.partner', string='Customs Broker')
    customs_clearance_date = fields.Date()
    customs_duty = fields.Monetary(currency_field='currency_id')
    currency_id = fields.Many2one(related='deal_id.currency_id', store=True)
    state = fields.Selection([
        ('planned', 'Planned'), ('booked', 'Booked'), ('departed', 'Departed'),
        ('customs', 'Customs Clearance'), ('arrived', 'Arrived'), ('delivered', 'Delivered'), ('cancelled', 'Cancelled'),
    ], default='planned', required=True, tracking=True, index=True)
    attachment_ids = fields.Many2many('ir.attachment', 'international_shipment_attachment_rel', 'shipment_id', 'attachment_id', string='Shipping and Customs Documents')
    notes = fields.Html()
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('international.purchase.shipment') or 'New'
        return super().create(vals_list)

    def action_depart(self):
        self.write({'state': 'departed'})

    def action_customs(self):
        self.write({'state': 'customs'})

    def action_arrive(self):
        for shipment in self:
            shipment.write({'state': 'arrived', 'actual_arrival': fields.Date.context_today(shipment)})

    def action_deliver(self):
        self.write({'state': 'delivered'})


class InternationalPaymentMilestone(models.Model):
    _name = 'international.purchase.milestone'
    _description = 'International Purchase Payment Milestone'
    _order = 'due_date, sequence, id'

    sequence = fields.Integer(default=10)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True)
    name = fields.Char(required=True)
    milestone_type = fields.Selection([
        ('advance', 'Advance'), ('production', 'Production'), ('shipment', 'Shipment'),
        ('documents', 'Documents Presented'), ('arrival', 'Arrival'), ('acceptance', 'Acceptance'), ('other', 'Other'),
    ], default='other', required=True)
    due_date = fields.Date()
    percent = fields.Float(digits=(5, 2))
    amount = fields.Monetary(currency_field='currency_id')
    currency_id = fields.Many2one(related='deal_id.currency_id', store=True)
    state = fields.Selection([('planned', 'Planned'), ('due', 'Due'), ('paid', 'Paid'), ('waived', 'Waived')], default='planned', required=True)
    payment_reference = fields.Char()
    notes = fields.Text()
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)

    @api.constrains('percent', 'amount')
    def _check_milestone_values(self):
        for milestone in self:
            if not 0 <= milestone.percent <= 100 or milestone.amount < 0:
                raise ValidationError(_('Milestone percentage must be 0–100 and amount cannot be negative.'))


class InternationalPurchasePayment(models.Model):
    _name = 'international.purchase.payment'
    _description = 'International Purchase Payment'
    _inherit = ['mail.thread']
    _order = 'payment_date desc, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True, tracking=True)
    milestone_id = fields.Many2one('international.purchase.milestone', ondelete='set null')
    payment_date = fields.Date(required=True, default=fields.Date.context_today)
    payment_type = fields.Selection([('advance', 'Advance'), ('lc', 'LC Settlement'), ('bank', 'Bank Transfer'), ('final', 'Final Payment'), ('other', 'Other')], required=True, default='bank')
    amount = fields.Monetary(required=True, currency_field='currency_id')
    currency_id = fields.Many2one(related='deal_id.currency_id', store=True)
    bank_id = fields.Many2one('res.partner', string='Paying Bank', domain=[('is_company', '=', True)])
    reference = fields.Char()
    state = fields.Selection([('draft', 'Draft'), ('paid', 'Paid'), ('reversed', 'Reversed')], default='draft', required=True, tracking=True)
    account_payment_id = fields.Many2one('account.payment', readonly=True)
    attachment_ids = fields.Many2many('ir.attachment', 'international_payment_attachment_rel', 'payment_id', 'attachment_id', string='Payment Documents')
    notes = fields.Char()
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('international.purchase.payment') or 'New'
        return super().create(vals_list)

    @api.constrains('amount')
    def _check_payment_amount(self):
        for payment in self:
            if payment.amount <= 0:
                raise ValidationError(_('Payment amount must be greater than zero.'))

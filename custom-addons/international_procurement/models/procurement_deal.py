from datetime import datetime, time

from odoo import api, fields, models, _, Command
from odoo.exceptions import UserError, ValidationError


class InternationalPurchaseDeal(models.Model):
    _name = 'international.purchase.deal'
    _description = 'International Purchase Deal'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'request_date desc, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    title = fields.Char(required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('rfq', 'Request for Quotation'), ('tender', 'Tender Open'),
        ('evaluation', 'Evaluation'), ('awarded', 'Awarded'), ('ordered', 'Purchase Order Created'),
        ('shipping', 'In Transit'), ('received', 'Received'), ('closed', 'Closed'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, index=True)
    procurement_method = fields.Selection([
        ('rfq', 'Request for Quotation'), ('tender', 'Competitive Tender'),
        ('direct', 'Direct Purchase'), ('framework', 'Framework Agreement'),
    ], required=True, default='rfq', tracking=True)
    procurement_type_id = fields.Many2one('international.procurement.type', ondelete='restrict')
    category_id = fields.Many2one('international.procurement.category', ondelete='restrict')
    requester_id = fields.Many2one('res.users', default=lambda self: self.env.user, tracking=True)
    buyer_id = fields.Many2one('res.users', tracking=True)
    vendor_id = fields.Many2one('res.partner', string='Awarded Supplier', domain=[('supplier_rank', '>', 0)], tracking=True)
    supplier_country_id = fields.Many2one('res.country', related='vendor_id.country_id', store=True)
    origin_country_id = fields.Many2one('res.country', string='Country of Origin', tracking=True)
    request_date = fields.Date(required=True, default=fields.Date.context_today)
    quotation_deadline = fields.Date(tracking=True)
    expected_delivery_date = fields.Date(tracking=True)
    agreement_number = fields.Char(tracking=True)
    agreement_date = fields.Date()
    agreement_expiry_date = fields.Date()
    incoterm_id = fields.Many2one('international.incoterm', ondelete='restrict')
    loading_port_id = fields.Many2one('international.port', string='Port of Loading', ondelete='restrict')
    discharge_port_id = fields.Many2one('international.port', string='Port of Discharge', ondelete='restrict')
    payment_term_id = fields.Many2one('account.payment.term')
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    line_ids = fields.One2many('international.purchase.line', 'deal_id', string='Purchase Lines')
    bid_ids = fields.One2many('international.purchase.bid', 'deal_id', string='Supplier Bids')
    selected_bid_id = fields.Many2one('international.purchase.bid', string='Selected Bid', tracking=True)
    lc_ids = fields.One2many('international.purchase.lc', 'deal_id', string='Letters of Credit')
    guarantee_ids = fields.One2many('international.purchase.guarantee', 'deal_id', string='Bank Guarantees')
    shipment_ids = fields.One2many('international.purchase.shipment', 'deal_id', string='Shipments')
    milestone_ids = fields.One2many('international.purchase.milestone', 'deal_id', string='Payment Milestones')
    payment_ids = fields.One2many('international.purchase.payment', 'deal_id', string='Payments')
    attachment_ids = fields.Many2many('ir.attachment', 'international_deal_attachment_rel', 'deal_id', 'attachment_id', string='Tender and Contract Documents')
    purchase_order_id = fields.Many2one('purchase.order', readonly=True, copy=False)
    amount_total = fields.Monetary(compute='_compute_amount_total', store=True, currency_field='currency_id')
    amount_company_currency = fields.Monetary(compute='_compute_amount_company_currency', currency_field='company_currency_id')
    company_currency_id = fields.Many2one(related='company_id.currency_id', store=True)
    amount_paid = fields.Monetary(compute='_compute_amount_paid', store=True, currency_field='currency_id')
    balance_due = fields.Monetary(compute='_compute_amount_paid', store=True, currency_field='currency_id')
    lc_count = fields.Integer(compute='_compute_counts')
    guarantee_count = fields.Integer(compute='_compute_counts')
    shipment_count = fields.Integer(compute='_compute_counts')
    bid_count = fields.Integer(compute='_compute_counts')
    risk_notes = fields.Html()
    evaluation_notes = fields.Html()
    contract_terms = fields.Html()
    internal_notes = fields.Html()

    _international_deal_name_company_uniq = models.Constraint(
        'unique(name, company_id)',
        'Deal reference must be unique per company.',
    )

    @api.depends('line_ids.amount_total')
    def _compute_amount_total(self):
        for deal in self:
            deal.amount_total = sum(deal.line_ids.mapped('amount_total'))

    @api.depends('amount_total', 'currency_id', 'company_id', 'request_date')
    def _compute_amount_company_currency(self):
        for deal in self:
            date = deal.request_date or fields.Date.context_today(deal)
            deal.amount_company_currency = deal.currency_id._convert(
                deal.amount_total, deal.company_id.currency_id, deal.company_id, date,
            ) if deal.currency_id and deal.company_id else 0

    @api.depends('payment_ids.amount', 'payment_ids.state', 'amount_total')
    def _compute_amount_paid(self):
        for deal in self:
            deal.amount_paid = sum(deal.payment_ids.filtered(lambda payment: payment.state == 'paid').mapped('amount'))
            deal.balance_due = deal.amount_total - deal.amount_paid

    @api.depends('lc_ids', 'guarantee_ids', 'shipment_ids', 'bid_ids')
    def _compute_counts(self):
        for deal in self:
            deal.lc_count = len(deal.lc_ids)
            deal.guarantee_count = len(deal.guarantee_ids)
            deal.shipment_count = len(deal.shipment_ids)
            deal.bid_count = len(deal.bid_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('international.purchase.deal') or 'New'
        return super().create(vals_list)

    @api.constrains('quotation_deadline', 'expected_delivery_date', 'agreement_date', 'agreement_expiry_date')
    def _check_deal_dates(self):
        for deal in self:
            if deal.agreement_date and deal.agreement_expiry_date and deal.agreement_expiry_date < deal.agreement_date:
                raise ValidationError(_('Agreement expiry must be on or after its effective date.'))
            if deal.expected_delivery_date and deal.request_date and deal.expected_delivery_date < deal.request_date:
                raise ValidationError(_('Expected delivery cannot be before the purchase request date.'))

    def action_submit_rfq(self):
        for deal in self:
            if not deal.line_ids:
                raise UserError(_('Add at least one product line before sending a request for quotation.'))
            deal.state = 'rfq'

    def action_open_tender(self):
        self.write({'state': 'tender'})

    def action_start_evaluation(self):
        self.write({'state': 'evaluation'})

    def action_award(self):
        for deal in self:
            if deal.procurement_method == 'direct' and not deal.selected_bid_id and deal.vendor_id:
                deal.state = 'awarded'
                continue
            minimum_quotes = int(self.env['ir.config_parameter'].sudo().get_param('international_procurement.minimum_quotes', '3') or 0)
            valid_bids = deal.bid_ids.filtered(lambda bid: bid.status != 'rejected')
            if deal.procurement_method in ('rfq', 'tender') and len(set(valid_bids.mapped('supplier_id').ids)) < minimum_quotes:
                raise UserError(_('This competitive procurement requires at least %s supplier quotations before award.') % minimum_quotes)
            if not deal.selected_bid_id or deal.selected_bid_id.deal_id != deal:
                raise UserError(_('Select a supplier bid belonging to this deal before awarding it.'))
            if deal.selected_bid_id.currency_id != deal.currency_id:
                raise UserError(_('Use the same currency as the deal when recording and comparing supplier bids.'))
            deal.vendor_id = deal.selected_bid_id.supplier_id
            deal.state = 'awarded'

    def action_create_purchase_order(self):
        self.ensure_one()
        if self.purchase_order_id:
            return self.action_open_purchase_order()
        if self.state != 'awarded' or not self.vendor_id:
            raise UserError(_('Award the deal to a supplier before creating a purchase order.'))
        if not self.line_ids:
            raise UserError(_('Add product lines before creating a purchase order.'))
        order_lines = []
        planned_date = datetime.combine(self.expected_delivery_date, time(12, 0)) if self.expected_delivery_date else False
        for line in self.line_ids:
            taxes = line.tax_ids.ids or line.product_id.supplier_taxes_id.filtered(
                lambda tax: tax.company_id == self.company_id
            ).ids
            order_lines.append(Command.create({
                'product_id': line.product_id.id,
                'name': line.description or line.product_id.display_name,
                'product_qty': line.quantity,
                'product_uom_id': line.uom_id.id,
                'price_unit': line.unit_price,
                'date_planned': planned_date or fields.Datetime.now(),
                'tax_ids': [Command.set(taxes)],
            }))
        order_values = {
            'partner_id': self.vendor_id.id,
            'company_id': self.company_id.id,
            'currency_id': self.currency_id.id,
            'date_order': fields.Datetime.now(),
            'origin': self.name,
            'partner_ref': self.agreement_number or self.name,
            'payment_term_id': self.payment_term_id.id,
            'incoterm_id': self.incoterm_id.id,
            'order_line': order_lines,
        }
        if self.incoterm_id:
            standard_incoterm = self.env['account.incoterms'].search([('code', '=', self.incoterm_id.code)], limit=1)
            if standard_incoterm:
                order_values['incoterm_id'] = standard_incoterm.id
        order = self.env['purchase.order'].create(order_values)
        self.purchase_order_id = order
        self.state = 'ordered'
        return self.action_open_purchase_order()

    def action_create_vendor_bill(self):
        """Create/open the supplier bill through Odoo's standard purchase workflow.

        The purchase app controls billable quantities, taxes, accounts and receipt
        policy. Its native action creates a draft vendor bill; it does not post it.
        """
        self.ensure_one()
        if not self.purchase_order_id:
            raise UserError(_('Create the purchase order before creating a vendor bill.'))
        if self.purchase_order_id.state not in ('purchase', 'done'):
            raise UserError(_('Confirm the purchase order before creating a vendor bill.'))
        existing_bills = self.purchase_order_id.invoice_ids.filtered(
            lambda move: move.move_type == 'in_invoice' and move.state != 'cancel'
        )
        if existing_bills:
            return {
                'type': 'ir.actions.act_window',
                'name': _('Supplier Bills'),
                'res_model': 'account.move',
                'view_mode': 'list,form',
                'domain': [('id', 'in', existing_bills.ids)],
                'context': {'default_move_type': 'in_invoice'},
            }
        # Odoo 19 native action applies invoice policy and links the bill to PO lines.
        return self.purchase_order_id.action_create_invoice()

    def action_open_purchase_order(self):
        self.ensure_one()
        if not self.purchase_order_id:
            return False
        return {
            'type': 'ir.actions.act_window', 'name': _('Purchase Order'),
            'res_model': 'purchase.order', 'res_id': self.purchase_order_id.id,
            'view_mode': 'form', 'target': 'current',
        }

    def action_mark_shipping(self):
        self.write({'state': 'shipping'})

    def action_mark_received(self):
        self.write({'state': 'received'})

    def action_close(self):
        self.write({'state': 'closed'})

    def action_cancel(self):
        for deal in self:
            if deal.purchase_order_id and deal.purchase_order_id.state not in ('cancel', 'draft', 'sent'):
                raise UserError(_('Cancel the confirmed purchase order before cancelling this deal.'))
            deal.state = 'cancelled'

    def action_open_lcs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Letters of Credit'),
            'res_model': 'international.purchase.lc', 'view_mode': 'list,form',
            'domain': [('deal_id', '=', self.id)], 'context': {'default_deal_id': self.id},
        }

    def action_open_guarantees(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Bank Guarantees'),
            'res_model': 'international.purchase.guarantee', 'view_mode': 'list,form',
            'domain': [('deal_id', '=', self.id)], 'context': {'default_deal_id': self.id},
        }

    def action_open_shipments(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Shipments'),
            'res_model': 'international.purchase.shipment', 'view_mode': 'list,form',
            'domain': [('deal_id', '=', self.id)], 'context': {'default_deal_id': self.id},
        }


class InternationalPurchaseLine(models.Model):
    _name = 'international.purchase.line'
    _description = 'International Purchase Line'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='deal_id.currency_id', store=True)
    product_id = fields.Many2one('product.product', required=True, ondelete='restrict')
    description = fields.Char(required=True)
    quantity = fields.Float(required=True, default=1)
    uom_id = fields.Many2one('uom.uom', required=True, default=lambda self: self.env.ref('uom.product_uom_unit'))
    unit_price = fields.Monetary(required=True, currency_field='currency_id')
    tax_ids = fields.Many2many('account.tax', string='Purchase Taxes', domain=[('type_tax_use', '=', 'purchase')])
    amount_untaxed = fields.Monetary(compute='_compute_amount_total', store=True, currency_field='currency_id')
    amount_tax = fields.Monetary(compute='_compute_amount_total', store=True, currency_field='currency_id')
    amount_total = fields.Monetary(compute='_compute_amount_total', store=True, currency_field='currency_id')

    @api.depends('quantity', 'unit_price', 'tax_ids', 'product_id', 'deal_id.vendor_id')
    def _compute_amount_total(self):
        for line in self:
            line.amount_untaxed = line.quantity * line.unit_price
            taxes = line.tax_ids.compute_all(
                line.unit_price, currency=line.currency_id, quantity=line.quantity,
                product=line.product_id, partner=line.deal_id.vendor_id,
            ) if line.tax_ids else {'total_included': line.amount_untaxed}
            line.amount_total = taxes['total_included']
            line.amount_tax = line.amount_total - line.amount_untaxed

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for line in self:
            if line.product_id:
                line.description = line.product_id.display_name
                line.uom_id = line.product_id.uom_po_id
                line.unit_price = line.product_id.standard_price
                line.tax_ids = line.product_id.supplier_taxes_id.filtered(lambda tax: tax.company_id == line.deal_id.company_id)


class InternationalPurchaseBid(models.Model):
    _name = 'international.purchase.bid'
    _description = 'International Supplier Bid'
    _order = 'total_score desc, bid_date desc'

    name = fields.Char(required=True)
    deal_id = fields.Many2one('international.purchase.deal', required=True, ondelete='cascade', index=True)
    supplier_id = fields.Many2one('res.partner', required=True, domain=[('supplier_rank', '>', 0)], ondelete='restrict')
    bid_reference = fields.Char()
    bid_date = fields.Date(required=True, default=fields.Date.context_today)
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    amount = fields.Monetary(required=True, currency_field='currency_id')
    validity_date = fields.Date()
    delivery_days = fields.Integer()
    technical_score = fields.Float(digits=(5, 2))
    commercial_score = fields.Float(digits=(5, 2))
    total_score = fields.Float(compute='_compute_total_score', store=True, digits=(5, 2))
    status = fields.Selection([('received', 'Received'), ('under_review', 'Under Review'), ('selected', 'Selected'), ('rejected', 'Rejected')], default='received')
    attachment_ids = fields.Many2many('ir.attachment', 'international_bid_attachment_rel', 'bid_id', 'attachment_id', string='Bid Documents')
    notes = fields.Html()
    company_id = fields.Many2one(related='deal_id.company_id', store=True, index=True)

    @api.depends('technical_score', 'commercial_score')
    def _compute_total_score(self):
        for bid in self:
            bid.total_score = (bid.technical_score + bid.commercial_score) / 2

    @api.constrains('technical_score', 'commercial_score')
    def _check_scores(self):
        for bid in self:
            if not 0 <= (bid.technical_score or 0) <= 100 or not 0 <= (bid.commercial_score or 0) <= 100:
                raise ValidationError(_('Bid scores must be between 0 and 100.'))

    def action_select(self):
        for bid in self:
            bid.deal_id.selected_bid_id = bid
            bid.status = 'selected'

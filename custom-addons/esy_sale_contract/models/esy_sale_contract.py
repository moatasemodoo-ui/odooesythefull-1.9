# -*- coding: utf-8 -*-
"""General sales contracts (esy.sale.contract).

Deliberately NOT ``sale.contract``: Odoo 19 Community has no general
contract model, and ``sale.contract`` is the technical name of the OCA
``sale_contract`` module. Using the ``esy.`` prefix keeps this product
model from ever colliding with it. The only contract model already in
this repo, ``real.estate.contract``, is property-specific (it requires
a real estate unit) and is left untouched.
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class EsySaleContract(models.Model):
    _name = 'esy.sale.contract'
    _description = 'General Sales Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    name = fields.Char(string='Contract Number', required=True, copy=False,
                       default='New', tracking=True)
    partner_id = fields.Many2one(
        'res.partner', string='Customer', required=True, tracking=True,
        domain=[('customer_rank', '>', 0)])
    company_id = fields.Many2one(
        'res.company', string='Company', required=True, tracking=True,
        default=lambda self: self.env.company)
    currency_id = fields.Many2one(
        'res.currency', string='Currency', related='company_id.currency_id',
        store=True, readonly=True)
    user_id = fields.Many2one(
        'res.users', string='Salesperson', tracking=True,
        default=lambda self: self.env.user)
    contract_type = fields.Selection([
        ('sale', 'Sales'),
        ('service', 'Service'),
        ('supply', 'Supply / Framework'),
        ('maintenance', 'Maintenance'),
    ], string='Contract Type', required=True, default='sale', tracking=True)
    date_start = fields.Date(
        string='Start Date', required=True, tracking=True,
        default=fields.Date.context_today)
    date_end = fields.Date(string='End Date', tracking=True,
                           help='Leave empty for an open-ended contract.')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('active', 'Active'),
        ('expired', 'Expired'),
        ('cancelled', 'Cancelled'),
    ], string='Status', required=True, default='draft', copy=False,
        tracking=True)
    line_ids = fields.One2many(
        'esy.sale.contract.line', 'contract_id', string='Contract Lines',
        copy=True)
    order_ids = fields.One2many(
        'sale.order', 'contract_id', string='Sales Orders / Quotations',
        readonly=True)
    invoice_ids = fields.Many2many(
        'account.move', string='Invoices', compute='_compute_invoices',
        readonly=True)
    amount_total = fields.Monetary(
        string='Contract Value', compute='_compute_amounts', store=True,
        currency_field='currency_id', tracking=True)
    amount_invoiced = fields.Monetary(
        string='Invoiced Amount', compute='_compute_invoices',
        currency_field='currency_id')
    amount_remaining = fields.Monetary(
        string='Remaining Amount', compute='_compute_invoices',
        currency_field='currency_id')
    order_count = fields.Integer(
        string='Order Count', compute='_compute_counts')
    invoice_count = fields.Integer(
        string='Invoice Count', compute='_compute_counts')
    terms = fields.Text(string='Terms and Conditions')
    notes = fields.Html(string='Notes')
    active = fields.Boolean(string='Active', default=True)

    _contract_name_company_unique = models.Constraint(
        'unique(name, company_id)',
        'Contract number must be unique per company.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'esy.sale.contract') or 'New'
        return super().create(vals_list)

    @api.depends('line_ids.price_subtotal')
    def _compute_amounts(self):
        for contract in self:
            contract.amount_total = sum(
                contract.line_ids.mapped('price_subtotal'))

    @api.depends('order_ids', 'order_ids.invoice_ids',
                 'order_ids.invoice_ids.state',
                 'order_ids.invoice_ids.amount_total_signed')
    def _compute_invoices(self):
        for contract in self:
            invoices = contract.order_ids.invoice_ids.filtered(
                lambda m: m.move_type in ('out_invoice', 'out_refund')
                and m.state != 'cancel')
            contract.invoice_ids = invoices
            contract.amount_invoiced = sum(
                invoices.mapped('amount_total_signed'))
            contract.amount_remaining = (
                contract.amount_total - contract.amount_invoiced)

    @api.depends('order_ids', 'invoice_ids')
    def _compute_counts(self):
        for contract in self:
            contract.order_count = len(contract.order_ids)
            contract.invoice_count = len(contract.invoice_ids)

    @api.constrains('date_start', 'date_end')
    def _check_dates(self):
        for contract in self:
            if contract.date_start and contract.date_end \
                    and contract.date_end < contract.date_start:
                raise ValidationError(
                    _('Contract end date must be after the start date.'))

    @api.constrains('amount_total')
    def _check_amount(self):
        for contract in self:
            if contract.amount_total < 0:
                raise ValidationError(
                    _('Contract value cannot be negative.'))

    def action_activate(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(
                _('Only a draft contract can be activated.'))
        if not self.line_ids:
            raise UserError(
                _('Add at least one contract line before activating.'))
        if self.amount_total <= 0:
            raise UserError(
                _('Contract value must be positive before activating.'))
        if self.name == 'New':
            self.name = self.env['ir.sequence'].next_by_code(
                'esy.sale.contract') or 'New'
        self.state = 'active'

    def action_expire(self):
        for contract in self:
            if contract.state != 'active':
                raise UserError(
                    _('Only an active contract can be marked as expired.'))
            contract.state = 'expired'

    def action_cancel(self):
        for contract in self:
            if contract.state not in ('draft', 'active'):
                raise UserError(
                    _('Only a draft or active contract can be cancelled.'))
            contract.state = 'cancelled'

    def action_reset_to_draft(self):
        for contract in self:
            if contract.state != 'cancelled':
                raise UserError(
                    _('Only a cancelled contract can be reset to draft.'))
            contract.state = 'draft'

    @api.model
    def _cron_mark_expired(self):
        """Daily cron: active contracts whose end date has passed expire.

        Open-ended contracts (no end date) are never expired by the cron.
        """
        today = fields.Date.context_today(self)
        expired = self.search([
            ('state', '=', 'active'),
            ('date_end', '!=', False),
            ('date_end', '<', today),
        ])
        if expired:
            expired.write({'state': 'expired'})
        return True

    def action_create_quotation(self):
        """Create a quotation (sale.order) from the contract lines."""
        self.ensure_one()
        if self.state != 'active':
            raise UserError(
                _('Create quotations only from an active contract.'))
        # Contract lines carry no tax configuration: the contract value is
        # exactly qty * price_unit per line. Pin tax_ids to empty on the
        # generated lines (a stored, readonly=False compute in sale) so the
        # quotation total mirrors the contract value instead of silently
        # inheriting the product's taxes -- which in Odoo 19 default to the
        # company's default sale tax on every new product.
        order_lines = [(0, 0, {
            'product_id': line.product_id.id,
            'name': line.name,
            'product_uom_qty': line.product_uom_qty,
            'price_unit': line.price_unit,
            'tax_ids': [(5, 0, 0)],
        }) for line in self.line_ids]
        order = self.env['sale.order'].create({
            'partner_id': self.partner_id.id,
            'contract_id': self.id,
            'company_id': self.company_id.id,
            'user_id': self.user_id.id,
            'order_line': order_lines,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Quotation'),
            'res_model': 'sale.order',
            'res_id': order.id,
            'view_mode': 'form',
        }

    def action_view_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Sales Orders / Quotations'),
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': [('contract_id', '=', self.id)],
            'context': {'default_contract_id': self.id,
                        'default_partner_id': self.partner_id.id},
        }

    def action_view_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Invoices'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [('id', 'in', self.invoice_ids.ids)],
        }


class EsySaleContractLine(models.Model):
    _name = 'esy.sale.contract.line'
    _description = 'General Sales Contract Line'
    _order = 'contract_id, sequence, id'

    contract_id = fields.Many2one(
        'esy.sale.contract', string='Contract', required=True,
        ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', related='contract_id.company_id',
        store=True, readonly=True)
    currency_id = fields.Many2one(
        'res.currency', string='Currency',
        related='contract_id.currency_id', store=True, readonly=True)
    sequence = fields.Integer(string='Sequence', default=10)
    product_id = fields.Many2one(
        'product.product', string='Product',
        domain=[('sale_ok', '=', True)])
    name = fields.Char(string='Description', required=True)
    product_uom_qty = fields.Float(string='Quantity', default=1.0)
    price_unit = fields.Float(string='Unit Price')
    price_subtotal = fields.Monetary(
        string='Subtotal', compute='_compute_subtotal', store=True,
        currency_field='currency_id')

    @api.depends('product_uom_qty', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.price_subtotal = line.product_uom_qty * line.price_unit

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.name = self.product_id.display_name
            self.price_unit = self.product_id.lst_price

    @api.constrains('product_uom_qty', 'price_unit')
    def _check_line_values(self):
        for line in self:
            if line.product_uom_qty <= 0:
                raise ValidationError(
                    _('Contract line quantity must be positive.'))
            if line.price_unit < 0:
                raise ValidationError(
                    _('Contract line unit price cannot be negative.'))

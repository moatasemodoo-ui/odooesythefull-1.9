from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class RealEstateContract(models.Model):
    _name = 'real.estate.contract'
    _description = 'Property / Construction Contract'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(required=True, copy=False, default='New', tracking=True)
    contract_type = fields.Selection([
        ('sale', 'Property Sale'), ('rent', 'Property Rental'),
        ('construction', 'Construction Service'), ('maintenance', 'Maintenance Service'),
    ], required=True, default='sale', tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'), ('confirmed', 'Confirmed'), ('invoiced', 'Invoiced'),
        ('done', 'Completed'), ('cancelled', 'Cancelled'),
    ], required=True, default='draft', tracking=True)
    project_id = fields.Many2one('construction.project', tracking=True)
    unit_id = fields.Many2one('real.estate.unit', tracking=True, domain="[('project_id', '=', project_id)]")
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    date = fields.Date(required=True, default=fields.Date.context_today)
    start_date = fields.Date()
    end_date = fields.Date()
    amount = fields.Monetary(currency_field='currency_id', required=True, tracking=True)
    deposit_amount = fields.Monetary(currency_field='currency_id')
    recurring_period = fields.Selection([('month', 'Monthly'), ('quarter', 'Quarterly'), ('year', 'Yearly')], default='month')
    revenue_product_id = fields.Many2one('product.product', string='Invoice Product', domain=[('type', '=', 'service')])
    sale_order_id = fields.Many2one('sale.order', readonly=True, copy=False)
    invoice_ids = fields.Many2many('account.move', compute='_compute_invoices', string='Invoices')
    invoice_count = fields.Integer(compute='_compute_invoices')
    notes = fields.Html()

    @api.onchange('unit_id')
    def _onchange_unit_id(self):
        if self.unit_id:
            self.project_id = self.unit_id.project_id
            self.company_id = self.unit_id.company_id
            self.partner_id = self.unit_id.partner_id or self.partner_id
            if self.contract_type == 'rent' and self.unit_id.monthly_rent:
                self.amount = self.unit_id.monthly_rent
            elif self.contract_type == 'sale' and self.unit_id.sale_price:
                self.amount = self.unit_id.sale_price

    @api.onchange('contract_type')
    def _onchange_contract_type(self):
        if self.unit_id:
            if self.contract_type == 'rent' and self.unit_id.monthly_rent:
                self.amount = self.unit_id.monthly_rent
            elif self.contract_type == 'sale' and self.unit_id.sale_price:
                self.amount = self.unit_id.sale_price

    _contract_name_company_unique = models.Constraint(
        'unique(name, company_id)',
        'Contract number must be unique per company.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('real.estate.contract') or 'New'
        return super().create(vals_list)

    @api.depends('partner_id')
    def _compute_invoices(self):
        for contract in self:
            invoices = self.env['account.move'].search([('invoice_origin', '=', contract.name), ('move_type', '=', 'out_invoice'), ('company_id', '=', contract.company_id.id), ('state', '!=', 'cancel')])
            contract.invoice_ids = invoices
            contract.invoice_count = len(invoices)

    @api.constrains('amount', 'deposit_amount', 'start_date', 'end_date')
    def _check_contract_values(self):
        for contract in self:
            if contract.amount <= 0 or contract.deposit_amount < 0:
                raise ValidationError(_('Contract amount must be positive and deposit cannot be negative.'))
            if contract.start_date and contract.end_date and contract.end_date < contract.start_date:
                raise ValidationError(_('Contract end date must be after the start date.'))

    def action_confirm(self):
        for contract in self:
            if contract.unit_id and contract.contract_type in ('sale', 'rent'):
                if contract.unit_id.state not in ('available', 'reserved'):
                    raise UserError(_('This unit is not available for a new sale or rental contract.'))
                contract.unit_id.write({
                    'state': 'sold' if contract.contract_type == 'sale' else 'rented',
                    'partner_id': contract.partner_id.id,
                })
            contract.state = 'confirmed'

    def action_create_invoice(self):
        self.ensure_one()
        if self.state not in ('confirmed', 'invoiced'):
            raise UserError(_('Confirm the contract before creating an invoice.'))
        # Prevent duplicate invoices if the action is clicked again or the state was reset.
        existing_invoice = self.env['account.move'].search([
            ('move_type', '=', 'out_invoice'),
            ('company_id', '=', self.company_id.id),
            ('partner_id', '=', self.partner_id.id),
            ('invoice_origin', '=', self.name),
            ('state', '!=', 'cancel'),
        ], order='id desc', limit=1)
        if existing_invoice:
            self.state = 'invoiced'
            return {
                'type': 'ir.actions.act_window', 'name': _('Customer Invoice'),
                'res_model': 'account.move', 'res_id': existing_invoice.id,
                'view_mode': 'form', 'target': 'current',
            }
        product = self.revenue_product_id
        if not product:
            product = self.env['product.product'].search([('type', '=', 'service')], limit=1)
        if not product:
            raise UserError(_('Create a service product and select it as the Invoice Product first.'))
        journal = self.env['account.journal'].search([
            ('type', '=', 'sale'), ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError(_('No sales journal is configured for this company.'))
        account = product.property_account_income_id or product.categ_id.property_account_income_categ_id
        if not account:
            raise UserError(_('Set an income account on the invoice product or its product category.'))
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'company_id': self.company_id.id,
            'journal_id': journal.id,
            'invoice_origin': self.name,
            'invoice_date': fields.Date.context_today(self),
            'invoice_line_ids': [(0, 0, {
                'product_id': product.id,
                'name': '%s - %s' % (self.name, self.unit_id.display_name or self.contract_type),
                'quantity': 1,
                'price_unit': self.amount,
                'account_id': account.id,
                'tax_ids': [(6, 0, product.taxes_id.filtered(lambda tax: tax.company_id == self.company_id).ids)],
            })],
        })
        self.state = 'invoiced'
        return {
            'type': 'ir.actions.act_window', 'name': _('Customer Invoice'),
            'res_model': 'account.move', 'res_id': invoice.id, 'view_mode': 'form', 'target': 'current',
        }

    def action_complete(self):
        for contract in self:
            if contract.contract_type == 'rent' and contract.unit_id:
                other_active = self.search_count([
                    ('id', '!=', contract.id), ('unit_id', '=', contract.unit_id.id),
                    ('state', 'not in', ['cancelled', 'done']),
                ])
                if not other_active:
                    contract.unit_id.write({'state': 'available', 'partner_id': False})
            contract.state = 'done'

    def action_cancel(self):
        for contract in self:
            if contract.unit_id and contract.unit_id.partner_id == contract.partner_id:
                other_active = self.search_count([
                    ('id', '!=', contract.id), ('unit_id', '=', contract.unit_id.id),
                    ('state', 'not in', ['cancelled', 'done']),
                ])
                if not other_active:
                    contract.unit_id.write({'state': 'available', 'partner_id': False})
            contract.state = 'cancelled'

    def action_view_invoices(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Invoices'),
            'res_model': 'account.move', 'view_mode': 'list,form',
            'domain': [('invoice_origin', '=', self.name), ('move_type', '=', 'out_invoice'), ('company_id', '=', self.company_id.id), ('state', '!=', 'cancel')],
        }

    def action_create_quotation(self):
        self.ensure_one()
        if self.state not in ('confirmed', 'invoiced'):
            raise UserError(_('Confirm the contract before creating a quotation.'))
        product = self.revenue_product_id
        if not product:
            raise UserError(_('Select an Invoice Product first.'))
        if self.sale_order_id:
            order = self.sale_order_id
        else:
            order = self.env['sale.order'].create({
                'partner_id': self.partner_id.id,
                'company_id': self.company_id.id,
                'origin': self.name,
                'order_line': [(0, 0, {
                    'product_id': product.id,
                    'name': '%s - %s' % (self.name, self.unit_id.display_name or self.contract_type),
                    'product_uom_qty': 1,
                    'product_uom_id': product.uom_id.id,
                    'price_unit': self.amount,
                })],
            })
            self.sale_order_id = order
        return {
            'type': 'ir.actions.act_window', 'name': _('Quotation'),
            'res_model': 'sale.order', 'res_id': order.id, 'view_mode': 'form', 'target': 'current',
        }

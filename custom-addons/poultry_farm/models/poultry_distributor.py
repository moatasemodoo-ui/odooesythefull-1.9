# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class ResPartnerPoultryDistributor(models.Model):
    _inherit = 'res.partner'

    is_poultry_distributor = fields.Boolean(
        'Poultry Distributor',
        help='Mark this partner as a poultry distributor managed by the '
             'farm (sales, balances and statements are tracked).')
    poultry_sale_ids = fields.One2many(
        'poultry.flock.sale', 'partner_id', string='Poultry Sales')
    poultry_distributor_birds = fields.Integer(
        'Birds Sold (Poultry)', compute='_compute_poultry_distributor_totals')
    poultry_distributor_weight_kg = fields.Float(
        'Weight Sold (kg)', compute='_compute_poultry_distributor_totals')
    poultry_distributor_amount = fields.Float(
        'Sales Amount (Poultry)',
        compute='_compute_poultry_distributor_totals')
    poultry_distributor_sales_count = fields.Integer(
        'Poultry Sales Count', compute='_compute_poultry_distributor_totals')
    poultry_distributor_last_sale_date = fields.Date(
        'Last Poultry Sale', compute='_compute_poultry_distributor_totals')
    poultry_distributor_invoiced = fields.Float(
        'Invoiced (Poultry)', compute='_compute_poultry_distributor_totals')
    poultry_distributor_balance = fields.Float(
        'Outstanding Balance', compute='_compute_poultry_distributor_totals')
    poultry_distributor_paid = fields.Float(
        'Paid (Poultry)', compute='_compute_poultry_distributor_totals')

    @api.depends('poultry_sale_ids.count', 'poultry_sale_ids.weight_kg',
                 'poultry_sale_ids.amount', 'poultry_sale_ids.date')
    def _compute_poultry_distributor_totals(self):
        Move = self.env['account.move']
        for partner in self:
            sales = partner.poultry_sale_ids
            partner.poultry_distributor_birds = sum(sales.mapped('count'))
            partner.poultry_distributor_weight_kg = sum(
                sales.mapped('weight_kg'))
            partner.poultry_distributor_amount = sum(sales.mapped('amount'))
            partner.poultry_distributor_sales_count = len(sales)
            dates = [d for d in sales.mapped('date') if d]
            partner.poultry_distributor_last_sale_date = (
                max(dates) if dates else False)
            invoices = Move.search([
                ('partner_id', '=', partner.id),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
                ('company_id', 'in', self.env.companies.ids),
            ])
            invoiced = sum(invoices.mapped('amount_total'))
            balance = sum(invoices.mapped('amount_residual'))
            partner.poultry_distributor_invoiced = invoiced
            partner.poultry_distributor_balance = balance
            partner.poultry_distributor_paid = invoiced - balance

    def action_open_poultry_distributor_sales(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Poultry Sales'),
            'res_model': 'poultry.flock.sale',
            'view_mode': 'list,form',
            'domain': [('partner_id', '=', self.id)],
            'context': {'default_partner_id': self.id},
        }

    def action_open_poultry_distributor_statement(self):
        self.ensure_one()
        action = self.env.ref(
            'flousflow_accounting.'
            'flousflow_account_report_customer_statement_action',
            raise_if_not_found=False)
        if action:
            result = action.sudo().read()[0]
            result['context'] = {
                'default_report_type': 'customer_statement',
                'default_partner_ids': [(6, 0, [self.id])],
            }
            return result
        return {
            'type': 'ir.actions.act_window',
            'name': _('Distributor Invoices'),
            'res_model': 'account.move',
            'view_mode': 'list,form',
            'domain': [
                ('partner_id', '=', self.id),
                ('move_type', '=', 'out_invoice'),
                ('state', '=', 'posted'),
            ],
            'context': {'default_partner_id': self.id,
                        'default_move_type': 'out_invoice'},
        }

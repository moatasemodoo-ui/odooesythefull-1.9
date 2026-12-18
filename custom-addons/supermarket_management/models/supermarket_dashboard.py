# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

PIN_HASH_PARAM = 'supermarket_management.owner_pin_hash'
PIN_TOKEN_PARAM = 'supermarket_management.pin_token.%s'
PIN_TOKEN_EXPIRY_PARAM = 'supermarket_management.pin_token_expiry.%s'


def _hash_pin(pin, salt='odooesy-supermarket'):
    return hashlib.sha256(('%s:%s' % (salt, pin)).encode()).hexdigest()


class SupermarketDashboard(models.TransientModel):
    _name = 'supermarket.dashboard'
    _description = 'Supermarket Dashboard'

    @api.depends_context('lang')
    def _compute_display_name(self):
        for record in self:
            record.display_name = _('Supermarket Dashboard')

    today_sales = fields.Monetary(
        string="Today's Sales", currency_field='currency_id',
        compute='_compute_stats')
    today_orders = fields.Integer(
        string="Today's Orders", compute='_compute_stats')
    low_stock_count = fields.Integer(
        string='Low Stock Products', compute='_compute_stats')
    expiring_count = fields.Integer(
        string='Expiring Within 7 Days (lots)', compute='_compute_stats')
    expiring_value = fields.Monetary(
        string='Value Expiring Within 7 Days',
        currency_field='currency_id', compute='_compute_stats')
    month_waste_cost = fields.Monetary(
        string='Waste Cost This Month', currency_field='currency_id',
        compute='_compute_stats')
    month_waste_qty = fields.Float(
        string='Waste Quantity This Month', compute='_compute_stats')
    top_products = fields.Text(
        string='Top Sellers This Week', compute='_compute_stats')
    total_debt = fields.Monetary(
        string='Customers Owe Us', currency_field='currency_id',
        compute='_compute_stats')
    currency_id = fields.Many2one(
        'res.currency', default=lambda self: self.env.company.currency_id)

    # Profit is owner-only, hidden behind the PIN.
    profit_visible = fields.Boolean(
        string='Profit Visible', compute='_compute_profit')
    today_profit = fields.Monetary(
        string="Today's Estimated Profit", currency_field='currency_id',
        compute='_compute_profit',
        help='Estimated: POS sales excluding tax minus the standard '
             'cost of the goods sold. Zero while hidden.')

    # ------------------------------------------------------------------
    # PIN helpers (server-side: the compute below is the gatekeeper,
    # the view merely reflects what the server already decided)
    # ------------------------------------------------------------------
    @classmethod
    def pin_is_set(cls, env):
        return bool(env['ir.config_parameter'].sudo().get_param(
            PIN_HASH_PARAM))

    @classmethod
    def pin_check(cls, env, pin):
        stored = env['ir.config_parameter'].sudo().get_param(
            PIN_HASH_PARAM)
        return bool(stored) and stored == _hash_pin(pin or '')

    @classmethod
    def pin_grant_token(cls, env, user_id):
        params = env['ir.config_parameter'].sudo()
        token = secrets.token_hex(16)
        expiry = fields.Datetime.now() + timedelta(minutes=30)
        params.set_param(PIN_TOKEN_PARAM % user_id,
                         hashlib.sha256(token.encode()).hexdigest())
        params.set_param(PIN_TOKEN_EXPIRY_PARAM % user_id,
                         fields.Datetime.to_string(expiry))
        return token

    @classmethod
    def pin_token_valid(cls, env, user_id):
        params = env['ir.config_parameter'].sudo()
        token_hash = params.get_param(PIN_TOKEN_PARAM % user_id)
        expiry = params.get_param(PIN_TOKEN_EXPIRY_PARAM % user_id)
        if not token_hash or not expiry:
            return False
        return fields.Datetime.to_datetime(expiry) > fields.Datetime.now()

    @api.depends()
    def _compute_profit(self):
        today = fields.Date.context_today(self)
        company = self.env.company
        visible = self.pin_token_valid(self.env, self.env.uid)
        orders = self.env['pos.order'].sudo().search([
            ('company_id', '=', company.id),
            ('date_order', '>=', fields.Datetime.to_string(
                fields.Datetime.now().replace(
                    hour=0, minute=0, second=0, microsecond=0))),
            ('state', 'in', ('paid', 'done', 'invoiced')),
        ])
        profit = 0.0
        if visible:
            for line in orders.lines:
                product = line.product_id.with_company(company.id)
                profit += (line.price_subtotal
                           - line.qty * product.standard_price)
        for dash in self:
            dash.profit_visible = visible
            dash.today_profit = profit if visible else 0.0

    @api.depends()
    def _compute_stats(self):
        today = fields.Date.context_today(self)
        company = self.env.company
        start = fields.Datetime.to_string(
            fields.Datetime.now().replace(
                hour=0, minute=0, second=0, microsecond=0))
        orders = self.env['pos.order'].sudo().search([
            ('company_id', '=', company.id),
            ('date_order', '>=', start),
            ('state', 'in', ('paid', 'done', 'invoiced')),
        ])
        week_start = today - timedelta(days=today.weekday())
        week_lines = self.env['pos.order.line'].sudo().search([
            ('order_id.company_id', '=', company.id),
            ('order_id.date_order', '>=', fields.Datetime.to_string(
                fields.Datetime.to_datetime(week_start))),
            ('order_id.state', 'in', ('paid', 'done', 'invoiced')),
        ])
        top = {}
        for line in week_lines:
            name = line.product_id.display_name
            top[name] = top.get(name, 0.0) + line.qty
        top_text = '\n'.join(
            '%s — %s' % (name, qty)
            for name, qty in sorted(
                top.items(), key=lambda kv: kv[1], reverse=True)[:5])
        orderpoints = self.env['stock.warehouse.orderpoint'].sudo().search([
            ('company_id', '=', company.id),
            ('product_min_qty', '>', 0),
        ])
        low = sum(1 for op in orderpoints
                  if op.qty_on_hand <= op.product_min_qty)
        expiry_limit = fields.Datetime.to_string(
            fields.Datetime.now() + timedelta(days=7))
        quants = self.env['stock.quant'].sudo().search([
            ('company_id', '=', company.id),
            ('quantity', '>', 0),
            ('location_id.usage', '=', 'internal'),
            ('lot_id', '!=', False),
            ('use_expiration_date', '=', True),
            ('expiration_date', '!=', False),
            ('expiration_date', '<=', expiry_limit),
        ])
        month_start = today.replace(day=1)
        waste = self.env['supermarket.waste.record'].sudo().search([
            ('company_id', '=', company.id),
            ('state', '=', 'done'),
            ('date', '>=', month_start),
        ])
        debt_amounts = self.env['res.partner'].sudo()._debt_partner_amounts()
        for dash in self:
            dash.today_sales = sum(orders.mapped('amount_total'))
            dash.today_orders = len(orders)
            dash.low_stock_count = low
            dash.expiring_count = len(quants)
            dash.expiring_value = sum(
                quants.mapped('supermarket_value_at_risk'))
            dash.month_waste_cost = sum(waste.mapped('cost_amount'))
            dash.month_waste_qty = sum(waste.mapped('qty'))
            dash.top_products = top_text
            dash.total_debt = sum(debt_amounts.values())

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_enter_pin(self):
        return {
            'type': 'ir.actions.act_window',
            'name': _('Enter Owner PIN'),
            'res_model': 'supermarket.pin.verify',
            'view_mode': 'form',
            'target': 'new',
        }

    def action_open_debt_book(self):
        return self.env.ref(
            'supermarket_management.action_supermarket_debt_book').read()[0]

    def action_open_expiry_board(self):
        return self.env.ref(
            'supermarket_management.action_supermarket_expiry_board'
        ).read()[0]

    def action_open_today_orders(self):
        today = fields.Date.context_today(self)
        return {
            'type': 'ir.actions.act_window',
            'name': _("Today's Orders"),
            'res_model': 'pos.order',
            'view_mode': 'list,form',
            'domain': [('date_order', '>=', fields.Datetime.to_string(
                fields.Datetime.to_datetime(today)))],
        }

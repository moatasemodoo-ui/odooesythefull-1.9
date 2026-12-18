# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError


class PoultryFlock(models.Model):
    _name = 'poultry.flock'
    _description = 'Poultry Flock'
    _order = 'placement_date desc, id desc'

    name = fields.Char('Reference', readonly=True, copy=False,
                       default=lambda self: _('New'))
    company_id = fields.Many2one(
        'res.company', string='Company', required=True,
        default=lambda self: self.env.company)
    house_id = fields.Many2one(
        'poultry.house', string='House', required=True,
        domain="[('company_id', '=', company_id)]")
    warehouse_id = fields.Many2one(
        'stock.warehouse', string='Warehouse',
        domain="[('company_id', '=', company_id)]",
        help='المستودع الذي تسحب منه هذه الدفعة العلف والأدوية. يُؤخذ من العنبر عند إسكان الدفعة؛ وحركات مخزون هذه الدفعة تستخدم هذا المستودع.')
    flock_type = fields.Selection(
        [('broiler', 'Broiler'), ('layer', 'Layer')],
        string='Flock Type', required=True, default='broiler')
    breed = fields.Char('Breed / Strain')
    supplier_id = fields.Many2one('res.partner', string='Chick Supplier')
    purchase_id = fields.Many2one(
        'purchase.order', string='Source Purchase Order',
        domain="[('company_id', '=', company_id)]")
    placement_date = fields.Date(
        'Placement Date', required=True, default=fields.Date.context_today)
    initial_count = fields.Integer('Initial Chicks', required=True)
    chick_unit_price = fields.Float('Chick Unit Price')
    chick_cost = fields.Float(
        'Total Chick Cost', compute='_compute_chick_cost', store=True)
    chick_weight_kg = fields.Float(
        'Chick Weight (kg)', default=0.045,
        help='Average day-old chick weight, used for biomass gain / FCR.')
    program_id = fields.Many2one(
        'poultry.vaccination.program', string='Vaccination Program',
        domain="[('flock_type', '=', flock_type)]")
    state = fields.Selection(
        [('draft', 'Draft'), ('growing', 'Growing'),
         ('selling', 'Selling'), ('closed', 'Closed')],
        string='Status', default='draft', required=True)
    close_date = fields.Date('Closing Date', readonly=True)
    note = fields.Text('Notes')

    log_ids = fields.One2many('poultry.daily.log', 'flock_id',
                              string='Daily Logs')
    weighing_ids = fields.One2many('poultry.weighing', 'flock_id',
                                   string='Weighings')
    event_ids = fields.One2many('poultry.vaccination.event', 'flock_id',
                                string='Vaccination Events')
    expense_ids = fields.One2many('poultry.flock.expense', 'flock_id',
                                  string='Expenses')
    sale_ids = fields.One2many('poultry.flock.sale', 'flock_id',
                               string='Live Bird Sales')
    showroom_transfer_ids = fields.One2many(
        'poultry.showroom.transfer', 'flock_id',
        string='Showroom Transfers')
    showroom_count = fields.Integer(
        'Birds in Showroom', compute='_compute_showroom_count',
        store=True)
    sale_order_ids = fields.Many2many(
        'sale.order', string='Linked Sale Orders',
        help='Egg (or other) sale orders whose revenue belongs to this '
             'flock. Live-bird sales made from the flock are tracked '
             'separately and are not double-counted.')

    # ------------------------------------------------------------- counts
    age_days = fields.Integer('Age (days)', compute='_compute_age_days')
    mortality_total = fields.Integer(
        'Total Mortality', compute='_compute_log_totals', store=True)
    culls_total = fields.Integer(
        'Total Culls', compute='_compute_log_totals', store=True)
    sold_count = fields.Integer(
        'Birds Sold', compute='_compute_sale_totals', store=True)
    sold_weight_kg = fields.Float(
        'Weight Sold (kg)', compute='_compute_sale_totals', store=True)
    current_birds = fields.Integer(
        'Current Birds', compute='_compute_current_birds', store=True)
    mortality_pct = fields.Float(
        'Mortality %', compute='_compute_current_birds', store=True)
    livability_pct = fields.Float(
        'Livability %', compute='_compute_current_birds', store=True)

    # ------------------------------------------------------------- feeds/KPI
    feed_total_kg = fields.Float(
        'Total Feed (kg)', compute='_compute_feed_totals', store=True)
    feed_cost = fields.Float(
        'Feed Cost', compute='_compute_feed_totals', store=True)
    med_cost = fields.Float(
        'Medicine Cost', compute='_compute_feed_totals', store=True)
    vacc_cost = fields.Float(
        'Vaccination Cost', compute='_compute_vacc_cost', store=True)
    water_cost = fields.Float(
        'Water Cost', compute='_compute_water_cost', store=True)
    egg_total = fields.Integer(
        'Total Eggs', compute='_compute_log_totals', store=True)
    egg_broken = fields.Integer(
        'Broken Eggs', compute='_compute_log_totals', store=True)
    latest_avg_weight_kg = fields.Float(
        'Latest Avg Weight (kg)', compute='_compute_weighing_kpis',
        store=True)
    biomass_gain_kg = fields.Float(
        'Biomass Gain (kg)', compute='_compute_weighing_kpis', store=True)
    fcr = fields.Float(
        'FCR', compute='_compute_weighing_kpis', store=True,
        help='Feed Conversion Ratio = total feed ÷ biomass gain.')
    epef = fields.Float(
        'EPEF', compute='_compute_weighing_kpis', store=True,
        help='European Production Efficiency Factor = '
             '(livability % × live weight kg) ÷ (age days × FCR) × 100.')
    hen_day_pct = fields.Float(
        'Hen-Day %', compute='_compute_hen_day', store=True,
        help='Eggs ÷ hen-days (sum of daily closing hens) × 100.')

    # ------------------------------------------------------------- money
    expense_total = fields.Float(
        'Other Expenses', compute='_compute_expense_total', store=True)
    total_cost = fields.Float(
        'Total Cost', compute='_compute_money', store=True)
    revenue_total = fields.Float(
        'Total Revenue', compute='_compute_money', store=True)
    profit = fields.Float(
        'Profit / Loss', compute='_compute_money', store=True)
    cost_per_bird = fields.Float(
        'Cost per Bird', compute='_compute_money', store=True,
        help='Total cost ÷ initial chicks placed.')
    cost_per_kg = fields.Float(
        'Cost per kg Sold', compute='_compute_money', store=True)
    vacc_due_count = fields.Integer(
        'Vaccinations Due', compute='_compute_vacc_due')

    # ------------------------------------------------------------- computes
    @api.depends('initial_count', 'chick_unit_price')
    def _compute_chick_cost(self):
        for flock in self:
            flock.chick_cost = flock.initial_count * flock.chick_unit_price

    def _compute_age_days(self):
        today = fields.Date.context_today(self)
        for flock in self:
            end = flock.close_date or today
            flock.age_days = max(
                0, (end - flock.placement_date).days) if flock.placement_date else 0

    @api.depends('log_ids.mortality', 'log_ids.culls',
                 'log_ids.eggs_collected', 'log_ids.eggs_broken')
    def _compute_log_totals(self):
        for flock in self:
            flock.mortality_total = sum(flock.log_ids.mapped('mortality'))
            flock.culls_total = sum(flock.log_ids.mapped('culls'))
            flock.egg_total = sum(flock.log_ids.mapped('eggs_collected'))
            flock.egg_broken = sum(flock.log_ids.mapped('eggs_broken'))

    @api.depends('sale_ids.count', 'sale_ids.weight_kg')
    def _compute_sale_totals(self):
        for flock in self:
            flock.sold_count = sum(flock.sale_ids.mapped('count'))
            flock.sold_weight_kg = sum(flock.sale_ids.mapped('weight_kg'))

    @api.depends('showroom_transfer_ids.count',
                 'showroom_transfer_ids.state')
    def _compute_showroom_count(self):
        for flock in self:
            flock.showroom_count = sum(
                flock.showroom_transfer_ids.filtered(
                    lambda t: t.state == 'done').mapped('count'))

    @api.depends('initial_count', 'mortality_total', 'culls_total',
                 'sold_count', 'showroom_count')
    def _compute_current_birds(self):
        for flock in self:
            flock.current_birds = (flock.initial_count - flock.mortality_total
                                   - flock.culls_total - flock.sold_count
                                   - flock.showroom_count)
            if flock.initial_count:
                flock.mortality_pct = (flock.mortality_total
                                       / flock.initial_count * 100.0)
                flock.livability_pct = (
                    (flock.initial_count - flock.mortality_total
                     - flock.culls_total) / flock.initial_count * 100.0)
            else:
                flock.mortality_pct = 0.0
                flock.livability_pct = 0.0

    @api.depends('log_ids.feed_line_ids.qty_kg', 'log_ids.feed_line_ids.cost',
                 'log_ids.treatment_line_ids.cost')
    def _compute_feed_totals(self):
        for flock in self:
            feed_lines = flock.log_ids.mapped('feed_line_ids')
            flock.feed_total_kg = sum(feed_lines.mapped('qty_kg'))
            flock.feed_cost = sum(feed_lines.mapped('cost'))
            flock.med_cost = sum(
                flock.log_ids.mapped('treatment_line_ids').mapped('cost'))

    @api.depends('event_ids.cost', 'event_ids.state')
    def _compute_vacc_cost(self):
        for flock in self:
            flock.vacc_cost = sum(
                flock.event_ids.filtered(
                    lambda e: e.state == 'done').mapped('cost'))

    @api.depends('log_ids.water_cost')
    def _compute_water_cost(self):
        for flock in self:
            flock.water_cost = sum(flock.log_ids.mapped('water_cost'))

    @api.depends('weighing_ids.avg_weight_kg', 'weighing_ids.date',
                 'current_birds', 'sold_count', 'sold_weight_kg',
                 'feed_total_kg', 'initial_count', 'chick_weight_kg',
                 'livability_pct', 'placement_date', 'close_date')
    def _compute_weighing_kpis(self):
        today = fields.Date.context_today(self)
        for flock in self:
            latest = flock.weighing_ids.sorted('date')[-1:] \
                if flock.weighing_ids else flock.weighing_ids
            avg = latest.avg_weight_kg if latest else 0.0
            flock.latest_avg_weight_kg = avg
            biomass = (flock.current_birds * avg + flock.sold_weight_kg
                       - flock.initial_count * flock.chick_weight_kg)
            flock.biomass_gain_kg = biomass
            flock.fcr = (flock.feed_total_kg / biomass
                         if biomass > 0 else 0.0)
            age = 0
            if flock.placement_date:
                age = max(0, ((flock.close_date or today)
                              - flock.placement_date).days)
            flock.epef = (
                (flock.livability_pct * avg) / (age * flock.fcr) * 100.0
                if flock.flock_type == 'broiler' and age > 0
                and flock.fcr > 0 and avg > 0 else 0.0)

    @api.depends('log_ids.eggs_collected', 'log_ids.mortality',
                 'log_ids.culls', 'sale_ids.count', 'sale_ids.date',
                 'initial_count', 'egg_total')
    def _compute_hen_day(self):
        for flock in self:
            hen_days = 0
            dead = 0
            for log in flock.log_ids.sorted('date'):
                dead += log.mortality + log.culls
                sold = sum(flock.sale_ids.filtered(
                    lambda s: s.date <= log.date).mapped('count'))
                hen_days += flock.initial_count - dead - sold
            flock.hen_day_pct = (flock.egg_total / hen_days * 100.0
                                 if hen_days > 0 else 0.0)

    @api.depends('expense_ids.amount')
    def _compute_expense_total(self):
        for flock in self:
            flock.expense_total = sum(flock.expense_ids.mapped('amount'))

    @api.depends('chick_cost', 'feed_cost', 'med_cost', 'vacc_cost',
                 'water_cost', 'expense_total', 'sale_ids.amount',
                 'sale_order_ids', 'sale_order_ids.amount_total',
                 'initial_count', 'sold_weight_kg')
    def _compute_money(self):
        for flock in self:
            flock.total_cost = (flock.chick_cost + flock.feed_cost
                                + flock.med_cost + flock.vacc_cost
                                + flock.water_cost + flock.expense_total)
            flock.revenue_total = (
                sum(flock.sale_ids.mapped('amount'))
                + sum(flock.sale_order_ids.mapped('amount_total')))
            flock.profit = flock.revenue_total - flock.total_cost
            flock.cost_per_bird = (flock.total_cost / flock.initial_count
                                   if flock.initial_count else 0.0)
            flock.cost_per_kg = (flock.total_cost / flock.sold_weight_kg
                                 if flock.sold_weight_kg else 0.0)

    def _compute_vacc_due(self):
        today = fields.Date.context_today(self)
        for flock in self:
            flock.vacc_due_count = len(flock.event_ids.filtered(
                lambda e: e.state == 'pending' and e.due_date <= today))

    # ------------------------------------------------------------- actions
    @api.onchange('house_id')
    def _onchange_house_id(self):
        if self.house_id and self.house_id.warehouse_id:
            self.warehouse_id = self.house_id.warehouse_id

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code(
                    'poultry.flock') or _('New')
            if not vals.get('warehouse_id') and vals.get('house_id'):
                house = self.env['poultry.house'].browse(
                    vals['house_id'])
                if house.warehouse_id:
                    vals['warehouse_id'] = house.warehouse_id.id
        return super().create(vals_list)

    def action_place(self):
        for flock in self:
            if flock.state != 'draft':
                raise UserError(_('Only a draft flock can be placed.'))
            flock.state = 'growing'
            flock.house_id.state = 'occupied'

    def action_start_selling(self):
        for flock in self:
            if flock.state != 'growing':
                raise UserError(_('Only a growing flock can start selling.'))
            flock.state = 'selling'

    def action_close(self):
        for flock in self:
            if flock.state == 'closed':
                raise UserError(_('This flock is already closed.'))
            flock.write({'state': 'closed',
                         'close_date': fields.Date.context_today(flock)})
            house = flock.house_id
            if not house.flock_ids.filtered(
                    lambda f: f.id != flock.id
                    and f.state in ('growing', 'selling')):
                house.state = 'cleaning'

    def action_apply_program(self):
        self.ensure_one()
        if not self.program_id:
            raise UserError(_('Select a vaccination program first.'))
        Event = self.env['poultry.vaccination.event']
        created = 0
        for line in self.program_id.line_ids:
            exists = self.event_ids.filtered(
                lambda e: e.age_days == line.age_days
                and e.vaccine_name == line.vaccine_name)
            if exists:
                continue
            Event.create({
                'flock_id': self.id,
                'program_id': self.program_id.id,
                'age_days': line.age_days,
                'vaccine_name': line.vaccine_name,
                'product_id': line.product_id.id or False,
                'route': line.route,
                'due_date': self.placement_date
                + timedelta(days=line.age_days),
                'dose_qty': self.current_birds or self.initial_count,
                'note': line.note,
            })
            created += 1
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Vaccination Program'),
                'message': _('%s vaccination events scheduled.', created),
                'type': 'success',
                'sticky': False,
            },
        }

    def action_open_sale_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Sell Live Birds'),
            'res_model': 'poultry.sale.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_flock_id': self.id},
        }

    def action_open_showroom_transfer(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Transfer to Showroom'),
            'res_model': 'poultry.showroom.transfer',
            'view_mode': 'form',
            'target': 'current',
            'context': {'default_flock_id': self.id},
        }

    def action_view_logs(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Daily Logs'),
            'res_model': 'poultry.daily.log',
            'view_mode': 'list,form',
            'domain': [('flock_id', '=', self.id)],
            'context': {'default_flock_id': self.id},
        }

    def action_view_events(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Vaccination Events'),
            'res_model': 'poultry.vaccination.event',
            'view_mode': 'list,form',
            'domain': [('flock_id', '=', self.id)],
            'context': {'default_flock_id': self.id},
        }

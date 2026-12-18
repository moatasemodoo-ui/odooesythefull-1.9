# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


def _product_default_price(env, product, company, target_uom):
    """Default unit price for a poultry consumption product.

    Returns the price per ``target_uom``: the product cost
    (``standard_price``, read for ``company``) when set, otherwise the
    latest confirmed purchase price, otherwise 0.  Feed and treatment
    lines snapshot this into their editable ``unit_price`` so the line
    cost is always quantity x price, even when the product has no
    standard cost configured yet.
    """
    if not product:
        return 0.0
    product = product.with_company(company)
    price = product.standard_price or 0.0
    if price:
        return product.uom_id._compute_price(price, target_uom)
    line = env['purchase.order.line'].search([
        ('product_id', '=', product.id),
        ('order_id.company_id', '=', company.id),
        ('order_id.state', 'in', ('purchase', 'done')),
    ], order='date_order desc, id desc', limit=1)
    if line:
        from_uom = line.product_uom_id or product.uom_id
        return from_uom._compute_price(line.price_unit or 0.0, target_uom)
    return 0.0


class PoultryDailyLog(models.Model):
    _name = 'poultry.daily.log'
    _description = 'Poultry Daily Log'
    _order = 'date desc, id desc'

    _log_date_unique = models.Constraint(
        'unique(flock_id, date)',
        'There is already a daily log for this flock on this date.')

    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', related='flock_id.company_id',
        store=True, readonly=True)
    house_id = fields.Many2one(
        'poultry.house', string='House', related='flock_id.house_id',
        store=True, readonly=True)
    date = fields.Date('Date', required=True,
                       default=fields.Date.context_today)
    age_days = fields.Integer('Age (days)', compute='_compute_age_days')
    mortality = fields.Integer('Mortality', default=0)
    culls = fields.Integer('Culls', default=0)
    water_litres = fields.Float('Water (litres)')
    water_cost = fields.Float('Water Cost')
    temp_min = fields.Float('Min Temperature (°C)')
    temp_max = fields.Float('Max Temperature (°C)')
    eggs_collected = fields.Integer('Eggs Collected', default=0)
    eggs_broken = fields.Integer('Broken Eggs', default=0)
    closing_birds = fields.Integer(
        'Closing Birds', compute='_compute_closing_birds')
    feed_line_ids = fields.One2many(
        'poultry.daily.log.feed', 'log_id', string='Feed Issued')
    treatment_line_ids = fields.One2many(
        'poultry.daily.log.treatment', 'log_id', string='Treatments')
    egg_move_id = fields.Many2one(
        'stock.move', string='Egg Production Move', readonly=True,
        copy=False)
    egg_moved_qty = fields.Float(
        'Eggs Moved to Stock', readonly=True, copy=False, default=0.0)
    note = fields.Text('Notes')

    @api.depends('date', 'flock_id.placement_date')
    def _compute_age_days(self):
        for log in self:
            if log.date and log.flock_id.placement_date:
                log.age_days = max(
                    0, (log.date - log.flock_id.placement_date).days)
            else:
                log.age_days = 0

    @api.depends('flock_id.initial_count', 'flock_id.log_ids.mortality',
                 'flock_id.log_ids.culls', 'flock_id.sale_ids.count',
                 'flock_id.sale_ids.date',
                 'flock_id.showroom_transfer_ids.count',
                 'flock_id.showroom_transfer_ids.date',
                 'flock_id.showroom_transfer_ids.state', 'date')
    def _compute_closing_birds(self):
        for log in self:
            flock = log.flock_id
            dead = sum(flock.log_ids.filtered(
                lambda l: l.date <= log.date).mapped('mortality'))
            culled = sum(flock.log_ids.filtered(
                lambda l: l.date <= log.date).mapped('culls'))
            sold = sum(flock.sale_ids.filtered(
                lambda s: s.date <= log.date).mapped('count'))
            showroom = sum(flock.showroom_transfer_ids.filtered(
                lambda t: t.state == 'done'
                and t.date <= log.date).mapped('count'))
            log.closing_birds = (flock.initial_count - dead - culled
                                 - sold - showroom)

    # ------------------------------------------------------------ egg stock
    def _sync_egg_move(self):
        """Keep egg stock in step with eggs_collected: eggs are produced
        from the virtual production location into real stock, counted in
        single eggs (the egg product's base UoM).  egg_moved_qty tracks
        how many eggs this log has already pushed to stock, so edits move
        only the delta."""
        helper = self.env['poultry.stock.helper']
        egg_template = self.env.ref(
            'poultry_farm.product_egg', raise_if_not_found=False)
        egg_product = egg_template.product_variant_id if egg_template \
            else egg_template
        for log in self:
            delta = (log.eggs_collected or 0) - log.egg_moved_qty
            if not delta or not egg_product:
                continue
            warehouse = helper._farm_warehouse_for(
                log.flock_id.warehouse_id, log.company_id)
            if not warehouse:
                continue
            if delta > 0:
                src = helper._farm_production_location()
                dest = warehouse.lot_stock_id
                qty = delta
            else:
                src = warehouse.lot_stock_id
                dest = helper._farm_production_location()
                qty = -delta
            move = helper._farm_do_move(
                egg_product, qty, egg_product.uom_id, src, dest,
                _('Eggs: %s', log.flock_id.name), log.company_id)
            if not log.egg_move_id:
                log.egg_move_id = move
            log.egg_moved_qty = log.eggs_collected or 0
        return True

    @api.model_create_multi
    def create(self, vals_list):
        logs = super().create(vals_list)
        for log in logs:
            if log.eggs_collected:
                log._sync_egg_move()
        return logs

    def write(self, vals):
        res = super().write(vals)
        if 'eggs_collected' in vals:
            for log in self:
                log._sync_egg_move()
        return res

    def unlink(self):
        helper = self.env['poultry.stock.helper']
        for log in self:
            if log.egg_moved_qty:
                warehouse = helper._farm_warehouse_for(
                    log.flock_id.warehouse_id, log.company_id)
                egg_template = self.env.ref(
                    'poultry_farm.product_egg', raise_if_not_found=False)
                egg_product = egg_template.product_variant_id \
                    if egg_template else egg_template
                if warehouse and egg_product:
                    helper._farm_do_move(
                        egg_product, log.egg_moved_qty,
                        egg_product.uom_id, warehouse.lot_stock_id,
                        helper._farm_production_location(),
                        _('Eggs reversed: %s', log.flock_id.name),
                        log.company_id)
        return super().unlink()


class PoultryDailyLogFeed(models.Model):
    _name = 'poultry.daily.log.feed'
    _description = 'Daily Log Feed Line'
    _order = 'id'

    log_id = fields.Many2one(
        'poultry.daily.log', string='Daily Log', required=True,
        ondelete='cascade')
    product_id = fields.Many2one(
        'product.product', string='Feed Product', required=True,
        domain="[('is_poultry_product', '=', True), "
               "('poultry_purpose', '=', 'consumption')]")
    phase = fields.Selection(
        [('starter', 'Starter'), ('grower', 'Grower'),
         ('finisher', 'Finisher'), ('layer', 'Layer'),
         ('pullet', 'Pullet Grower'), ('other', 'Other')],
        string='Feed Phase', default='starter', required=True)
    qty = fields.Float('Quantity', required=True, default=0.0)
    uom_id = fields.Many2one(
        'uom.uom', string='Unit', required=True,
        default=lambda self: self.env.ref('uom.product_uom_kgm'))
    qty_kg = fields.Float(
        'Quantity (kg)', compute='_compute_qty_kg', store=True)
    unit_price = fields.Float(
        'Price per kg',
        help='Feed price per kilogram. Defaults to the product cost '
             '(or its last purchase price) and can be edited. '
             'Cost = quantity (kg) x this price.')
    cost = fields.Float(
        'Cost', compute='_compute_cost', store=True, readonly=True)
    move_id = fields.Many2one('stock.move', string='Stock Move',
                              readonly=True, copy=False)

    @api.depends('qty', 'uom_id')
    def _compute_qty_kg(self):
        kg = self.env.ref('uom.product_uom_kgm')
        for line in self:
            if line.uom_id:
                line.qty_kg = line.uom_id._compute_quantity(
                    line.qty, kg, round=False, raise_if_failure=False)
            else:
                line.qty_kg = line.qty

    @api.depends('qty_kg', 'unit_price')
    def _compute_cost(self):
        for line in self:
            line.cost = line.qty_kg * line.unit_price

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            company = self.log_id.company_id or self.env.company
            kg = self.env.ref('uom.product_uom_kgm')
            self.unit_price = _product_default_price(
                self.env, self.product_id, company, kg)

    def _issue_move(self):
        helper = self.env['poultry.stock.helper']
        log = self.log_id
        warehouse = helper._farm_warehouse_for(
            log.flock_id.warehouse_id, log.company_id)
        if not warehouse:
            raise UserError(_('No warehouse found for this company.'))
        move = helper._farm_do_move(
            self.product_id, self.qty, self.uom_id,
            warehouse.lot_stock_id, helper._farm_consumption_location(),
            _('Feed: %s', log.flock_id.name), log.company_id)
        self.move_id = move

    def _reverse_move(self):
        helper = self.env['poultry.stock.helper']
        if self.move_id:
            helper._farm_reverse_move(
                self.move_id, _('Feed reversed: %s',
                                self.log_id.flock_id.name))
            self.move_id = False

    @api.model_create_multi
    def create(self, vals_list):
        kg = self.env.ref('uom.product_uom_kgm')
        for vals in vals_list:
            if vals.get('product_id') and 'unit_price' not in vals:
                log = self.env['poultry.daily.log'].browse(
                    vals.get('log_id'))
                company = log.company_id or self.env.company
                product = self.env['product.product'].browse(
                    vals['product_id'])
                vals['unit_price'] = _product_default_price(
                    self.env, product, company, kg)
        lines = super().create(vals_list)
        for line in lines:
            if line.qty:
                line._issue_move()
        return lines

    def write(self, vals):
        tracked = {'product_id', 'qty', 'uom_id'}
        if tracked & set(vals):
            for line in self:
                line._reverse_move()
            res = super().write(vals)
            if 'product_id' in vals and 'unit_price' not in vals:
                kg = self.env.ref('uom.product_uom_kgm')
                for line in self:
                    company = line.log_id.company_id or self.env.company
                    line.unit_price = _product_default_price(
                        self.env, line.product_id, company, kg)
            for line in self:
                if line.qty:
                    line._issue_move()
            return res
        return super().write(vals)

    def unlink(self):
        for line in self:
            line._reverse_move()
        return super().unlink()


class PoultryDailyLogTreatment(models.Model):
    _name = 'poultry.daily.log.treatment'
    _description = 'Daily Log Treatment Line'
    _order = 'id'

    log_id = fields.Many2one(
        'poultry.daily.log', string='Daily Log', required=True,
        ondelete='cascade')
    name = fields.Char('Medicine / Vaccine', required=True)
    product_id = fields.Many2one(
        'product.product', string='Stock Product',
        domain="[('is_poultry_product', '=', True), "
               "('poultry_purpose', '=', 'consumption')]",
        help='Optional: when set, the quantity is issued from stock.')
    qty = fields.Float('Quantity', default=0.0)
    uom_id = fields.Many2one('uom.uom', string='Unit')
    unit_price = fields.Float(
        'Unit Price',
        help='Price per product unit. Defaults to the product cost '
             '(or its last purchase price) and can be edited. '
             'Cost = quantity x this price.')
    cost = fields.Float(
        'Cost', compute='_compute_cost', store=True, readonly=True)
    move_id = fields.Many2one('stock.move', string='Stock Move',
                              readonly=True, copy=False)
    note = fields.Char('Notes')

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.uom_id = self.product_id.uom_id
            if not self.name:
                self.name = self.product_id.display_name
            company = self.log_id.company_id or self.env.company
            self.unit_price = _product_default_price(
                self.env, self.product_id, company,
                self.product_id.uom_id)

    @api.depends('product_id', 'qty', 'uom_id', 'unit_price')
    def _compute_cost(self):
        for line in self:
            if not line.product_id or not line.qty:
                line.cost = 0.0
                continue
            uom = line.uom_id or line.product_id.uom_id
            qty_in_product_uom = uom._compute_quantity(
                line.qty, line.product_id.uom_id)
            line.cost = qty_in_product_uom * line.unit_price

    def _issue_move(self):
        if not self.product_id or not self.qty:
            return
        helper = self.env['poultry.stock.helper']
        log = self.log_id
        warehouse = helper._farm_warehouse_for(
            log.flock_id.warehouse_id, log.company_id)
        if not warehouse:
            raise UserError(_('No warehouse found for this company.'))
        uom = self.uom_id or self.product_id.uom_id
        move = helper._farm_do_move(
            self.product_id, self.qty, uom,
            warehouse.lot_stock_id, helper._farm_consumption_location(),
            _('Treatment: %s', log.flock_id.name), log.company_id)
        self.move_id = move

    def _reverse_move(self):
        helper = self.env['poultry.stock.helper']
        if self.move_id:
            helper._farm_reverse_move(
                self.move_id, _('Treatment reversed: %s',
                                self.log_id.flock_id.name))
            self.move_id = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('product_id') and 'unit_price' not in vals:
                log = self.env['poultry.daily.log'].browse(
                    vals.get('log_id'))
                company = log.company_id or self.env.company
                product = self.env['product.product'].browse(
                    vals['product_id'])
                vals['unit_price'] = _product_default_price(
                    self.env, product, company, product.uom_id)
        lines = super().create(vals_list)
        for line in lines:
            line._issue_move()
        return lines

    def write(self, vals):
        tracked = {'product_id', 'qty', 'uom_id'}
        if tracked & set(vals):
            for line in self:
                line._reverse_move()
            res = super().write(vals)
            if 'product_id' in vals and 'unit_price' not in vals:
                for line in self:
                    if line.product_id:
                        company = (line.log_id.company_id
                                   or self.env.company)
                        line.unit_price = _product_default_price(
                            self.env, line.product_id, company,
                            line.product_id.uom_id)
            for line in self:
                line._issue_move()
            return res
        return super().write(vals)

    def unlink(self):
        for line in self:
            line._reverse_move()
        return super().unlink()

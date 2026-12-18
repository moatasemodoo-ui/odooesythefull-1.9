# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models


class PoultryFeedForecast(models.TransientModel):
    _name = 'poultry.feed.forecast'
    _description = 'Feed Stock Forecast'

    line_ids = fields.One2many(
        'poultry.feed.forecast.line', 'forecast_id', string='Lines',
        readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if 'line_ids' not in fields_list:
            return res
        today = fields.Date.context_today(self)
        company = self.env.company
        kg = self.env.ref('uom.product_uom_kgm')
        Log = self.env['poultry.daily.log']
        recent_logs = Log.search([
            ('company_id', '=', company.id),
            ('date', '>=', today - timedelta(days=30)),
            ('flock_id.state', 'in', ('growing', 'selling')),
        ])
        week_logs = recent_logs.filtered(
            lambda l: l.date >= today - timedelta(days=7))
        products = recent_logs.mapped('feed_line_ids.product_id')
        for xmlid in ('poultry_farm.product_feed_starter',
                      'poultry_farm.product_feed_grower',
                      'poultry_farm.product_feed_finisher'):
            seeded = self.env.ref(xmlid, raise_if_not_found=False)
            if seeded and seeded.product_variant_id not in products:
                products |= seeded.product_variant_id
        lines = []
        for product in products:
            week_kg = sum(week_logs.mapped('feed_line_ids').filtered(
                lambda fl: fl.product_id == product).mapped('qty_kg'))
            avg_daily = week_kg / 7.0
            stock_kg = product.qty_available
            if product.uom_id:
                stock_kg = product.uom_id._compute_quantity(
                    product.qty_available, kg, round=False,
                    raise_if_failure=False)
            if avg_daily > 0:
                days_left = stock_kg / avg_daily
                state = 'low' if days_left < 5 else 'ok'
            else:
                days_left = 0.0
                state = 'idle'
            lines.append((0, 0, {
                'product_id': product.id,
                'stock_kg': stock_kg,
                'avg_daily_kg': avg_daily,
                'days_left': days_left,
                'state': state,
            }))
        res['line_ids'] = lines
        return res


class PoultryFeedForecastLine(models.TransientModel):
    _name = 'poultry.feed.forecast.line'
    _description = 'Feed Forecast Line'

    forecast_id = fields.Many2one(
        'poultry.feed.forecast', string='Forecast', required=True,
        ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Feed Product')
    stock_kg = fields.Float('Stock (kg)')
    avg_daily_kg = fields.Float('Avg Daily Use (kg)')
    days_left = fields.Float('Days Left')
    state = fields.Selection(
        [('ok', 'Sufficient'), ('low', 'Runs Out Soon'),
         ('idle', 'No Recent Use')],
        string='Status')

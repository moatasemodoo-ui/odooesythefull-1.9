# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PoultryWeighing(models.Model):
    _name = 'poultry.weighing'
    _description = 'Poultry Weighing'
    _order = 'date desc, id desc'

    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', related='flock_id.company_id',
        store=True, readonly=True)
    date = fields.Date('Date', required=True,
                       default=fields.Date.context_today)
    age_days = fields.Integer('Age (days)', compute='_compute_age_days')
    sample_count = fields.Integer('Sample Size (birds)', required=True)
    total_weight_kg = fields.Float('Total Sample Weight (kg)',
                                   required=True)
    avg_weight_kg = fields.Float(
        'Average Weight (kg)', compute='_compute_avg', store=True)
    avg_weight_g = fields.Float(
        'Average Weight (g)', compute='_compute_avg', store=True)
    adg_g = fields.Float(
        'ADG (g/day)', compute='_compute_avg', store=True,
        help='Average Daily Gain since placement.')
    uniformity_pct = fields.Float(
        'Uniformity %',
        help='Share of sampled birds within ±10% of the average '
             '(entered manually when measured).')
    note = fields.Char('Notes')

    @api.depends('date', 'flock_id.placement_date')
    def _compute_age_days(self):
        for rec in self:
            if rec.date and rec.flock_id.placement_date:
                rec.age_days = max(
                    0, (rec.date - rec.flock_id.placement_date).days)
            else:
                rec.age_days = 0

    @api.depends('total_weight_kg', 'sample_count', 'date',
                 'flock_id.placement_date', 'flock_id.chick_weight_kg')
    def _compute_avg(self):
        for rec in self:
            if rec.sample_count:
                rec.avg_weight_kg = rec.total_weight_kg / rec.sample_count
            else:
                rec.avg_weight_kg = 0.0
            rec.avg_weight_g = rec.avg_weight_kg * 1000.0
            age = 0
            if rec.date and rec.flock_id.placement_date:
                age = max(0, (rec.date - rec.flock_id.placement_date).days)
            chick_g = (rec.flock_id.chick_weight_kg or 0.0) * 1000.0
            rec.adg_g = ((rec.avg_weight_g - chick_g) / age
                         if age > 0 else 0.0)

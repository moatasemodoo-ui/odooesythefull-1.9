# -*- coding: utf-8 -*-
from datetime import timedelta

from odoo import api, fields, models


class PoultryDashboard(models.TransientModel):
    _name = 'poultry.dashboard'
    _description = 'Poultry Dashboard'
    name = fields.Char('Name', default='لوحة مؤشرات المزرعة', readonly=True)

    active_flocks = fields.Integer(
        'Active Flocks', compute='_compute_stats')
    birds_alive = fields.Integer('Birds Alive', compute='_compute_stats')
    mortality_today = fields.Integer(
        "Today's Mortality", compute='_compute_stats')
    eggs_today = fields.Integer("Today's Eggs", compute='_compute_stats')
    vacc_due = fields.Integer(
        'Vaccinations Due (3 days)', compute='_compute_stats')
    vacc_overdue = fields.Integer(
        'Vaccinations Overdue', compute='_compute_stats')
    houses_occupied = fields.Integer(
        'Occupied Houses', compute='_compute_stats')
    houses_total = fields.Integer('Total Houses', compute='_compute_stats')

    @api.depends()
    def _compute_stats(self):
        today = fields.Date.context_today(self)
        company = self.env.company
        Flock = self.env['poultry.flock']
        Log = self.env['poultry.daily.log']
        Event = self.env['poultry.vaccination.event']
        House = self.env['poultry.house']
        active = Flock.search([
            ('company_id', '=', company.id),
            ('state', 'in', ('growing', 'selling'))])
        today_logs = Log.search([
            ('company_id', '=', company.id), ('date', '=', today)])
        for dash in self:
            dash.active_flocks = len(active)
            dash.birds_alive = sum(active.mapped('current_birds'))
            dash.mortality_today = sum(
                today_logs.mapped('mortality')) + sum(
                today_logs.mapped('culls'))
            dash.eggs_today = sum(today_logs.mapped('eggs_collected'))
            dash.vacc_due = Event.search_count([
                ('company_id', '=', company.id), ('state', '=', 'pending'),
                ('due_date', '>=', today),
                ('due_date', '<=', today + timedelta(days=3))])
            dash.vacc_overdue = Event.search_count([
                ('company_id', '=', company.id), ('state', '=', 'pending'),
                ('due_date', '<', today)])
            dash.houses_occupied = House.search_count([
                ('company_id', '=', company.id), ('state', '=', 'occupied')])
            dash.houses_total = House.search_count(
                [('company_id', '=', company.id)])

    def action_open_due_vaccinations(self):
        today = fields.Date.context_today(self)
        return {
            'type': 'ir.actions.act_window',
            'name': 'Vaccinations Due',
            'res_model': 'poultry.vaccination.event',
            'view_mode': 'list,form',
            'domain': [('state', '=', 'pending'),
                       ('due_date', '<=', today + timedelta(days=7))],
        }

    def action_open_active_flocks(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Active Flocks',
            'res_model': 'poultry.flock',
            'view_mode': 'list,form',
            'domain': [('state', 'in', ('growing', 'selling'))],
        }

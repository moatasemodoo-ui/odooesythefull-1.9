# -*- coding: utf-8 -*-
from odoo import fields, models

EXPENSE_TYPES = [
    ('fuel', 'Fuel & Diesel'),
    ('water', 'Water'),
    ('labour', 'Labour'),
    ('litter', 'Litter'),
    ('transport', 'Transport & Fees'),
    ('electricity', 'Electricity & Generator'),
    ('other', 'Other'),
]


class PoultryFlockExpense(models.Model):
    _name = 'poultry.flock.expense'
    _description = 'Flock Expense'
    _order = 'date desc, id desc'

    flock_id = fields.Many2one(
        'poultry.flock', string='Flock', required=True, ondelete='cascade')
    company_id = fields.Many2one(
        'res.company', string='Company', related='flock_id.company_id',
        store=True, readonly=True)
    date = fields.Date('Date', required=True,
                       default=fields.Date.context_today)
    expense_type = fields.Selection(
        EXPENSE_TYPES, string='Expense Type', required=True,
        default='other')
    amount = fields.Float('Amount', required=True)
    note = fields.Char('Notes')

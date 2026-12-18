# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EsyClinicLeave(models.Model):
    """Doctor leave (إجازة الطبيب).

    A leave blocks the whole covered days for that doctor: the
    appointment constraint rejects any active appointment whose
    local date falls inside a leave period.
    """

    _name = 'esy.clinic.leave'
    _description = 'إجازة الطبيب'
    _order = 'date_from desc'

    name = fields.Char(
        string='الإجازة', compute='_compute_name', store=True)
    doctor_id = fields.Many2one(
        'esy.clinic.doctor', string='الطبيب', required=True,
        ondelete='cascade', index=True)
    date_from = fields.Date(
        string='من تاريخ', required=True, default=fields.Date.today)
    date_to = fields.Date(
        string='إلى تاريخ', required=True, default=fields.Date.today)
    reason = fields.Char(string='السبب')

    @api.depends('doctor_id', 'date_from', 'date_to')
    def _compute_name(self):
        for row in self:
            row.name = '%s (%s ← %s)' % (
                row.doctor_id.name or '',
                row.date_from or '', row.date_to or '')

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for row in self:
            if row.date_from and row.date_to \
                    and row.date_to < row.date_from:
                raise ValidationError(_(
                    'تاريخ نهاية الإجازة قبل تاريخ بدايتها.'))

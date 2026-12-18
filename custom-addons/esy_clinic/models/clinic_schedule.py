# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class EsyClinicSchedule(models.Model):
    """Doctor weekly schedule (دوام الطبيب).

    One row = one working period of one weekday for one doctor; a
    doctor may hold several periods per day (morning/evening).
    Stage 1 (19.0.3.0.0) of the clinic completion plan, decision D2:
    a lightweight module-owned schedule instead of resource.calendar.

    Enforcement lives on the appointment: when a doctor has ANY
    schedule rows, new/changed appointments must fall inside a period
    of their weekday; a doctor with no rows at all is unrestricted
    (schedule simply not configured yet).
    """

    _name = 'esy.clinic.schedule'
    _description = 'دوام الطبيب'
    _order = 'doctor_id, weekday, hour_from'

    name = fields.Char(
        string='الفترة', compute='_compute_name', store=True)
    doctor_id = fields.Many2one(
        'esy.clinic.doctor', string='الطبيب', required=True,
        ondelete='cascade', index=True)
    weekday = fields.Selection(
        [('0', 'الاثنين'), ('1', 'الثلاثاء'), ('2', 'الأربعاء'),
         ('3', 'الخميس'), ('4', 'الجمعة'), ('5', 'السبت'), ('6', 'الأحد')],
        string='يوم الأسبوع', required=True,
        help='قيمة النص تطابق weekday() في بايثون: 0 = الاثنين … 6 = الأحد.')
    hour_from = fields.Float(string='من الساعة', required=True)
    hour_to = fields.Float(string='إلى الساعة', required=True)

    @api.depends('doctor_id', 'weekday', 'hour_from', 'hour_to')
    def _compute_name(self):
        weekday_labels = dict(self._fields['weekday'].selection)
        for row in self:
            row.name = '%s — %s %s-%s' % (
                row.doctor_id.name or '',
                weekday_labels.get(row.weekday, ''),
                '%02d:%02d' % (
                    int(row.hour_from or 0),
                    int(round((row.hour_from or 0) % 1 * 60))),
                '%02d:%02d' % (
                    int(row.hour_to or 0),
                    int(round((row.hour_to or 0) % 1 * 60))))

    @api.constrains('hour_from', 'hour_to')
    def _check_hours(self):
        for row in self:
            if not (0 <= row.hour_from < row.hour_to <= 24):
                raise ValidationError(_(
                    'فترة دوام غير صحيحة: يجب أن تكون ساعة البداية '
                    'أصغر من ساعة النهاية، وكلتاهما بين 0 و24.'))

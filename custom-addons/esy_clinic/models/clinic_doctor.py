# -*- coding: utf-8 -*-
from odoo import fields, models


class EsyClinicDoctor(models.Model):
    """Clinic doctor (الأطباء).

    Mirrors the Doctors table of the clinic appointment design:
    a doctor may handle several appointments (1:M).
    """

    _name = 'esy.clinic.doctor'
    _description = 'طبيب العيادة'
    _order = 'name'

    name = fields.Char(string='اسم الطبيب', required=True)
    specialty = fields.Char(string='التخصص', required=True)
    user_id = fields.Many2one(
        'res.users', string='حساب المستخدم المرتبط',
        help='حساب الدخول الخاص بالطبيب؛ يُستخدم لعرض «طابوري اليوم» '
             'لهذا الطبيب فقط.')
    default_duration = fields.Float(
        string='مدة الموعد الافتراضية (ساعات)', default=0.5,
        help='تُستخدم تلقائيًا عند إنشاء موعد جديد لهذا الطبيب.')
    appointment_ids = fields.One2many(
        'esy.clinic.appointment', 'doctor_id', string='المواعيد')
    appointment_count = fields.Integer(
        string='عدد المواعيد', compute='_compute_appointment_count')

    def _compute_appointment_count(self):
        for doctor in self:
            doctor.appointment_count = len(doctor.appointment_ids)

    def action_open_appointments(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'مواعيد الطبيب',
            'res_model': 'esy.clinic.appointment',
            'view_mode': 'list,form,calendar',
            'domain': [('doctor_id', '=', self.id)],
            'context': {'default_doctor_id': self.id},
        }

# -*- coding: utf-8 -*-
from odoo import api, fields, models


class EsyClinicPrescription(models.Model):
    """Prescription (الوصفة الطبية).

    Stage 2 (19.0.4.0.0). Belongs to a visit; printable as a PDF
    with the clinic header. Access is restricted at the model level
    to doctors and the clinic manager — reception has no access
    rows for this model at all (research amendment: the clinical
    record is for health professionals only).
    """

    _name = 'esy.clinic.prescription'
    _description = 'وصفة طبية'
    _order = 'date desc'

    name = fields.Char(
        string='الوصفة', compute='_compute_name', store=True)
    visit_id = fields.Many2one(
        'esy.clinic.visit', string='الزيارة', required=True,
        ondelete='cascade', index=True)
    patient_id = fields.Many2one(
        related='visit_id.patient_id', string='المريض',
        store=True, readonly=True)
    doctor_id = fields.Many2one(
        related='visit_id.doctor_id', string='الطبيب',
        store=True, readonly=True)
    date = fields.Date(
        string='التاريخ', required=True, default=fields.Date.today)
    line_ids = fields.One2many(
        'esy.clinic.prescription.line', 'prescription_id',
        string='الأدوية')
    note = fields.Text(string='تعليمات إضافية')

    @api.depends('visit_id', 'date')
    def _compute_name(self):
        for rx in self:
            rx.name = 'وصفة %s (%s)' % (
                rx.visit_id.patient_id.name or '',
                rx.date or '')


class EsyClinicPrescriptionLine(models.Model):
    """Prescription line (سطر الوصفة)."""

    _name = 'esy.clinic.prescription.line'
    _description = 'سطر وصفة'
    _order = 'id'

    prescription_id = fields.Many2one(
        'esy.clinic.prescription', string='الوصفة', required=True,
        ondelete='cascade', index=True)
    medicine_id = fields.Many2one(
        'esy.clinic.medicine', string='الدواء', required=True,
        ondelete='restrict',
        help='اختر من قائمة أدوية العيادة أو اكتب اسمًا جديدًا '
             'فيُحفظ في القائمة للمرات القادمة.')
    dose = fields.Char(string='الجرعة', help='مثال: قرص واحد / 5 مل')
    frequency = fields.Char(
        string='التكرار', help='مثال: مرتان يوميًا بعد الأكل')
    duration = fields.Char(string='المدة', help='مثال: 5 أيام')
    note = fields.Char(string='ملاحظة')

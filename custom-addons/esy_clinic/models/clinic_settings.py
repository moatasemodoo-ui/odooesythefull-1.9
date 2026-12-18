# -*- coding: utf-8 -*-
from odoo import fields, models


class EsyClinicSettings(models.TransientModel):
    """Clinic settings (إعدادات فوترة العيادة) — stage 3.

    Stored as ir.config_parameter values:
    - esy_clinic.invoice_mode: 'one_step' (default — the desk
      creates + posts + collects in one action) or 'draft'
      (invoices wait for a reviewer, the pre-research behaviour).
    - esy_clinic.collect_at_arrival: clinics that collect the
      consultation fee at check-in get an «حضور + تحصيل» action on
      the appointment (research: collect before/after the visit is
      a per-clinic policy, so it is a setting, never hardcoded).
    """

    _inherit = 'res.config.settings'

    esy_clinic_invoice_mode = fields.Selection(
        [('one_step', 'صندوق بخطوة واحدة (إنشاء وترحيل وقبض)'),
         ('draft', 'مسودة تنتظر المراجعة قبل القبض')],
        string='وضع الفوترة', default='one_step',
        config_parameter='esy_clinic.invoice_mode')
    esy_clinic_collect_at_arrival = fields.Boolean(
        string='تحصيل رسم الكشف عند تسجيل الحضور',
        config_parameter='esy_clinic.collect_at_arrival')
    esy_clinic_whatsapp_reminders = fields.Boolean(
        string='تفعيل تأكيدات وتذكيرات واتساب',
        default=True,
        config_parameter='esy_clinic.whatsapp_reminders')
    esy_clinic_reminder_second = fields.Selection(
        [('morning', 'صباح يوم الموعد'),
         ('3days', 'قبل الموعد بثلاثة أيام'),
         ('off', 'بدون تذكير ثانٍ')],
        string='التذكير الثاني', default='morning',
        config_parameter='esy_clinic.reminder_second')

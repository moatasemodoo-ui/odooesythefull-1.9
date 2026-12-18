# -*- coding: utf-8 -*-
"""WhatsApp notifications for appointments (stage 4, 19.0.6.0.0).

Soft integration with flousflow_whatsapp — NO hard dependency:
when that module is absent, or no number is connected, every
send quietly returns False and the clinic works unchanged. The
send itself follows flousflow's own automation pattern (the one
esy_ai_assistant's daily summary uses): find a connected number,
find-or-create the conversation, and create the outbound message
directly in state 'queued' with a deterministic idempotency key.
message.queue_outbound is the interactive inbox RPC (it demands
the assigned agent + a composer lock) and must not be used by
automation.

Activation note: the clinic's messages start flowing the moment
a WhatsApp number is connected (QR scan) — until then the flags
stay unset and nothing is lost or faked.
"""
import logging
import re
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# The clinic operates in Yemen (UTC+3, no DST): stored datetimes
# are UTC, so local wall-clock = UTC + 3h.
LOCAL_OFFSET = timedelta(hours=3)


def _normalize_phone(phone):
    """Best-effort international form: a 9-digit Yemeni local
    number (7xxxxxxxx) gains the 967 country code."""
    digits = re.sub(r'\D', '', phone or '')
    if digits.startswith('00'):
        digits = digits[2:]
    if len(digits) == 9 and digits.startswith('7'):
        return '967' + digits
    return digits


class EsyClinicAppointmentNotify(models.Model):
    _inherit = 'esy.clinic.appointment'

    wa_confirmation_sent = fields.Boolean(
        string='أُرسل تأكيد واتساب', default=False, copy=False)
    wa_reminder_24h_sent = fields.Boolean(
        string='أُرسل تذكير ٢٤ ساعة', default=False, copy=False)
    wa_reminder_second_sent = fields.Boolean(
        string='أُرسل التذكير الثاني', default=False, copy=False)
    booking_note = fields.Char(string='ملاحظة الحجز')

    # ------------------------------------------------------------------
    # Transport
    # ------------------------------------------------------------------
    def _wa_enabled(self):
        param = self.env['ir.config_parameter'].sudo().get_param(
            'esy_clinic.whatsapp_reminders', 'True')
        return param not in ('False', '0', False)

    def _wa_send(self, body, key):
        """Queue one WhatsApp text for this appointment's patient.
        Returns True only when the message was actually queued."""
        self.ensure_one()
        try:
            Message = self.env['flousflow.whatsapp.message']
            Number = self.env['flousflow.whatsapp.number']
            Conversation = self.env['flousflow.whatsapp.conversation']
        except KeyError:
            return False
        try:
            phone = _normalize_phone(self.patient_id.phone)
            if not phone:
                return False
            existing = Message.sudo().search(
                [('client_idempotency_key', '=', key)], limit=1)
            if existing:
                return True
            numbers = Number.sudo().search(
                [('state', '=', 'connected')], order='company_id, id')
            if not numbers:
                return False
            number = numbers.filtered(
                lambda n: n.company_id == self.env.company)[:1] \
                or numbers[:1]
            conversation = Conversation.sudo().search([
                ('number_id', '=', number.id),
                ('company_id', '=', number.company_id.id),
                ('customer_phone_normalized', '=', phone),
                ('state', 'not in', ('closed', 'spam', 'blocked')),
            ], order='id', limit=1)
            if not conversation:
                conversation = Conversation.sudo().create({
                    'number_id': number.id,
                    'team_id': number.primary_team_id.id,
                    'company_id': number.company_id.id,
                    'customer_phone_normalized': phone,
                    'customer_display_name': self.patient_id.name,
                    'state': 'unassigned',
                })
            message = Message.sudo().create({
                'conversation_id': conversation.id,
                'direction': 'outbound',
                'source': 'odoo',
                'message_type': 'text',
                'body': body,
                'client_idempotency_key': key,
                'author_user_id': self.env.user.id,
                'state': 'queued',
                'next_attempt_at': fields.Datetime.now(),
            })
            conversation._notify_realtime('message', message)
            return True
        except Exception:
            _logger.exception(
                'esy_clinic: WhatsApp send failed for appointment %s',
                self.id)
            return False

    def _wa_when_text(self):
        local = self.date_start + LOCAL_OFFSET
        return local.strftime('%Y-%m-%d %H:%M')

    def _try_send_confirmation(self):
        self.ensure_one()
        if self.wa_confirmation_sent or not self._wa_enabled():
            return
        body = (
            'تم استلام حجزك في %(company)s.\n'
            'المريض: %(patient)s\n'
            'الطبيب: %(doctor)s\n'
            'الموعد: %(when)s\n'
            'سنذكّرك قبل موعدك. للاستفسار رد على هذه الرسالة.'
        ) % {
            'company': self.env.company.name,
            'patient': self.patient_id.name,
            'doctor': self.doctor_id.name,
            'when': self._wa_when_text(),
        }
        if self._wa_send(body, 'esy-clinic-confirm-%s' % self.id):
            self.wa_confirmation_sent = True

    def _try_send_reminder(self, kind):
        self.ensure_one()
        if not self._wa_enabled():
            return
        if kind == '24h':
            if self.wa_reminder_24h_sent:
                return
            flag = 'wa_reminder_24h_sent'
            lead = 'غدًا'
        else:
            if self.wa_reminder_second_sent:
                return
            flag = 'wa_reminder_second_sent'
            lead = 'اليوم' if kind == 'morning' else 'بعد ٣ أيام'
        body = (
            'تذكير بموعدك في %(company)s %(lead)s.\n'
            'المريض: %(patient)s\n'
            'الطبيب: %(doctor)s\n'
            'الموعد: %(when)s\n'
            'نرجو الحضور قبل الموعد بربع ساعة. '
            'لتأكيد حضورك رد بـ «نعم».'
        ) % {
            'company': self.env.company.name,
            'lead': lead,
            'patient': self.patient_id.name,
            'doctor': self.doctor_id.name,
            'when': self._wa_when_text(),
        }
        if self._wa_send(body, 'esy-clinic-remind-%s-%s' % (kind, self.id)):
            self.write({flag: True})

    # ------------------------------------------------------------------
    # Hooks + cron
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        now = fields.Datetime.now()
        for appt in records:
            try:
                if appt.state in ('booked', 'confirmed') \
                        and appt.date_start and appt.date_start > now:
                    appt._try_send_confirmation()
            except Exception:
                _logger.exception(
                    'esy_clinic: confirmation hook failed for %s',
                    appt.id)
        return records

    @api.model
    def _cron_send_reminders(self):
        """Hourly: the 24h reminder + the configurable second one.
        Never raises — a WhatsApp outage must not break the cron
        chain."""
        try:
            now = fields.Datetime.now()
            due_24h = self.search([
                ('state', 'in', ('booked', 'confirmed')),
                ('wa_reminder_24h_sent', '=', False),
                ('date_start', '>', now + timedelta(hours=23)),
                ('date_start', '<=', now + timedelta(hours=25)),
            ])
            for appt in due_24h:
                appt._try_send_reminder('24h')
            mode = self.env['ir.config_parameter'].sudo().get_param(
                'esy_clinic.reminder_second', 'morning')
            if mode == '3days':
                due = self.search([
                    ('state', 'in', ('booked', 'confirmed')),
                    ('wa_reminder_second_sent', '=', False),
                    ('date_start', '>', now + timedelta(hours=71)),
                    ('date_start', '<=', now + timedelta(hours=73)),
                ])
                for appt in due:
                    appt._try_send_reminder('3days')
            elif mode == 'morning':
                local_now = now + LOCAL_OFFSET
                if local_now.hour >= 6:
                    due = self.search([
                        ('state', 'in', ('booked', 'confirmed')),
                        ('wa_reminder_second_sent', '=', False),
                        ('date_day', '=', local_now.date()),
                        ('date_start', '>', now),
                    ])
                    for appt in due:
                        appt._try_send_reminder('morning')
        except Exception:
            _logger.exception('esy_clinic: reminder cron failed')
        return True

    # ------------------------------------------------------------------
    # Public booking (called by the website controller)
    # ------------------------------------------------------------------
    @api.model
    def book_public(self, name, phone, doctor_id, date_str, time_str,
                    note=''):
        """Create a booking from the public form. Raises UserError /
        ValidationError with an Arabic, patient-safe message on any
        problem; the schedule + overlap rules of the clinic apply
        exactly as for desk bookings."""
        name = (name or '').strip()
        phone = (phone or '').strip()
        if len(name) < 3:
            raise UserError('فضلًا أدخل الاسم الكامل.')
        if len(re.sub(r'\D', '', phone)) < 7:
            raise UserError('فضلًا أدخل رقم هاتف صحيحًا.')
        doctor = self.env['esy.clinic.doctor'].browse(
            int(doctor_id)).exists()
        if not doctor:
            raise UserError('الطبيب المختار غير متاح.')
        try:
            day = fields.Date.from_string(date_str)
            hour, minute = (int(p) for p in time_str.split(':'))
        except Exception:
            raise UserError('تاريخ أو وقت غير صحيح.')
        local_now = fields.Datetime.now() + LOCAL_OFFSET
        if day < local_now.date():
            raise UserError('لا يمكن الحجز في تاريخ مضى.')
        local_dt = fields.Datetime.from_string(
            '%s %02d:%02d:00' % (day, hour, minute))
        date_start = local_dt - LOCAL_OFFSET
        Patient = self.env['esy.clinic.patient']
        patient = Patient.search([('phone', '=', phone)], limit=1)
        if not patient:
            patient = Patient.create({'name': name, 'phone': phone})
        clash = self.search([
            ('patient_id', '=', patient.id),
            ('doctor_id', '=', doctor.id),
            ('date_day', '=', day),
            ('state', 'not in', ('cancelled', 'no_show')),
        ], limit=1)
        if clash:
            raise UserError(
                'يوجد لديك حجز قائم مع هذا الطبيب في هذا اليوم — '
                'تواصل مع العيادة لتغييره.')
        return self.create({
            'patient_id': patient.id,
            'doctor_id': doctor.id,
            'date_start': date_start,
            'duration': doctor.default_duration or 0.5,
            'booking_note': (note or '')[:120],
            'state': 'booked',
        })

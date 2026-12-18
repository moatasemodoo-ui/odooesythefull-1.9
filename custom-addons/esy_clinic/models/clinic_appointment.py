# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class EsyClinicAppointment(models.Model):
    """Clinic appointment (المواعيد).

    Every appointment belongs to exactly one patient and one doctor.
    Option (ب) adopted by the owner: the appointment carries a start
    datetime and a duration, and a hard constraint forbids two
    overlapping appointments for the same doctor (cancelled
    appointments never block a slot).

    Stage 1 (19.0.3.0.0): arrival workflow for the front desk —
    states «حضر» (arrived) and «لم يحضر» (no_show), walk-in
    registrations (حضور بلا حجز) sharing one daily queue with booked
    appointments via a per-doctor daily queue number, and a hard
    schedule/leave rule: once a doctor has any weekly schedule rows,
    appointments must fall inside a working period and outside his
    leaves (no manager override in this stage — adjust the schedule
    itself, which keeps the audit trail honest).
    """

    _name = 'esy.clinic.appointment'
    _description = 'موعد العيادة'
    _order = 'date_start desc'

    name = fields.Char(
        string='الموعد', compute='_compute_name', store=True)
    patient_id = fields.Many2one(
        'esy.clinic.patient', string='المريض', required=True,
        ondelete='restrict', index=True)
    doctor_id = fields.Many2one(
        'esy.clinic.doctor', string='الطبيب', required=True,
        ondelete='restrict', index=True)
    date_start = fields.Datetime(
        string='تاريخ ووقت الموعد', required=True,
        default=fields.Datetime.now)
    duration = fields.Float(
        string='المدة (ساعات)', default=0.5)
    date_end = fields.Datetime(
        string='ينتهي في', compute='_compute_date_end', store=True)
    date_day = fields.Date(
        string='اليوم', compute='_compute_date_day', store=True,
        index=True,
        help='يوم الموعد (UTC) — يُستخدم لمرشحات «اليوم» والطابور.')
    state = fields.Selection(
        [('booked', 'محجوز'),
         ('confirmed', 'مؤكد'),
         ('arrived', 'حضر'),
         ('done', 'مكتمل'),
         ('no_show', 'لم يحضر'),
         ('cancelled', 'ملغي')],
        string='الحالة', default='booked', required=True)
    is_walkin = fields.Boolean(
        string='حضور بلا حجز', default=False,
        help='المريض حضر مباشرة دون حجز مسبق؛ يُسجَّل حضوره فورًا '
             'ويأخذ رقم دوره في طابور اليوم مع الحاجزين.')
    queue_no = fields.Integer(
        string='رقم الدور', readonly=True, copy=False,
        help='رقم تسلسلي في طابور الطبيب لهذا اليوم، يُسنَد عند '
             'تسجيل الحضور.')
    followup_for_visit_id = fields.Many2one(
        'esy.clinic.visit', string='عودة لزيارة',
        ondelete='set null', index=True,
        help='عند حجز عودة: الزيارة الأصلية التي يراجعها المريض؛ '
             'الزيارة التي ستُفتح من هذا الموعد ترث رابط المراجعة '
             'تلقائيًا.')
    collect_at_arrival = fields.Boolean(
        string='التحصيل عند الحضور مفعّل',
        compute='_compute_collect_at_arrival',
        help='يعكس إعداد العيادة «تحصيل رسم الكشف عند الحضور».')

    def _compute_collect_at_arrival(self):
        enabled = self.env['ir.config_parameter'].sudo().get_param(
            'esy_clinic.collect_at_arrival') in ('True', '1', True)
        for appt in self:
            appt.collect_at_arrival = bool(enabled)

    def action_arrive_and_collect(self):
        """Check-in + collect the consultation fee in one desk
        action (only where the clinic enabled collect-at-arrival):
        arrive, open the visit (its default service line is
        seeded), complete it, then run the cashier path."""
        self.ensure_one()
        self.action_arrive()
        res = self.action_open_visit()
        visit = self.env['esy.clinic.visit'].browse(res['res_id'])
        if not visit.line_ids:
            raise UserError(_(
                'لا توجد خدمة افتراضية مضبوطة لهذا النوع/الطبيب — '
                'اضبط الخدمات والأسعار من إعدادات العيادة أولًا.'))
        if visit.state != 'done':
            visit.action_done()
        return visit.action_cashier_collect()

    def action_open_visit(self):
        """Open this appointment's visit, creating it when missing.

        Creating the visit completes the appointment (plan stage 2)
        and inherits the follow-up link when the appointment was
        booked as a return (followup_for_visit_id).
        """
        self.ensure_one()
        Visit = self.env['esy.clinic.visit']
        visit = Visit.search(
            [('appointment_id', '=', self.id)], limit=1)
        if not visit:
            vals = {
                'appointment_id': self.id,
                'patient_id': self.patient_id.id,
                'doctor_id': self.doctor_id.id,
                'date': self.date_start,
            }
            if self.followup_for_visit_id:
                vals['visit_type'] = 'followup'
                vals['origin_visit_id'] = \
                    self.followup_for_visit_id.id
            visit = Visit.create(vals)
            if self.state != 'done':
                self.write({'state': 'done'})
        return {
            'type': 'ir.actions.act_window',
            'name': 'زيارة',
            'res_model': 'esy.clinic.visit',
            'view_mode': 'form',
            'res_id': visit.id,
        }

    @api.depends('date_start')
    def _compute_date_day(self):
        for appt in self:
            appt.date_day = appt.date_start.date() if appt.date_start \
                else False

    @api.onchange('doctor_id')
    def _onchange_doctor_duration(self):
        if self.doctor_id and self.doctor_id.default_duration:
            self.duration = self.doctor_id.default_duration

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('duration') and vals.get('doctor_id'):
                doctor = self.env['esy.clinic.doctor'].browse(
                    vals['doctor_id'])
                if doctor.default_duration:
                    vals['duration'] = doctor.default_duration
        records = super().create(vals_list)
        for rec in records:
            if rec.is_walkin and rec.state in ('booked', 'confirmed'):
                rec.write({'state': 'arrived'})
                rec._assign_queue_no()
        return records

    def _assign_queue_no(self):
        """Give each record the next queue number of its doctor/day."""
        for appt in self:
            if appt.queue_no or not appt.date_day:
                continue
            siblings = self.search([
                ('doctor_id', '=', appt.doctor_id.id),
                ('date_day', '=', appt.date_day),
                ('queue_no', '!=', 0),
                ('id', '!=', appt.id),
            ])
            appt.queue_no = (max(siblings.mapped('queue_no')) + 1) \
                if siblings else 1

    @api.depends('patient_id', 'doctor_id', 'date_start')
    def _compute_name(self):
        for appt in self:
            parts = [appt.patient_id.name or '', appt.doctor_id.name or '']
            label = ' — '.join(p for p in parts if p)
            if appt.date_start:
                label = '%s (%s)' % (
                    label, fields.Datetime.to_string(appt.date_start))
            appt.name = label or 'موعد جديد'

    @api.depends('date_start', 'duration')
    def _compute_date_end(self):
        from datetime import timedelta
        for appt in self:
            if appt.date_start:
                appt.date_end = appt.date_start + timedelta(
                    hours=appt.duration or 0.5)
            else:
                appt.date_end = False

    @api.constrains('doctor_id', 'date_start', 'date_end', 'state')
    def _check_doctor_overlap(self):
        for appt in self:
            if appt.state == 'cancelled':
                continue
            if not appt.date_start or not appt.date_end:
                continue
            clash = self.env['esy.clinic.appointment'].search([
                ('id', '!=', appt.id),
                ('doctor_id', '=', appt.doctor_id.id),
                ('state', '!=', 'cancelled'),
                ('date_start', '<', appt.date_end),
                ('date_end', '>', appt.date_start),
            ], limit=1)
            if clash:
                raise ValidationError(_(
                    'يتعارض هذا الموعد مع موعد آخر للطبيب %(doctor)s '
                    'في نفس الوقت (%(when)s). غيّر الوقت أو الطبيب.',
                    doctor=appt.doctor_id.name,
                    when=fields.Datetime.to_string(clash.date_start)))

    @api.constrains('doctor_id', 'date_start', 'date_end', 'state')
    def _check_doctor_schedule(self):
        Schedule = self.env['esy.clinic.schedule']
        Leave = self.env['esy.clinic.leave']
        for appt in self:
            if appt.state in ('cancelled', 'no_show'):
                continue
            if not appt.date_start or not appt.date_end:
                continue
            doctor = appt.doctor_id
            local_start = fields.Datetime.context_timestamp(
                appt, appt.date_start)
            local_end = fields.Datetime.context_timestamp(
                appt, appt.date_end)
            leave = Leave.search([
                ('doctor_id', '=', doctor.id),
                ('date_from', '<=', local_start.date()),
                ('date_to', '>=', local_start.date()),
            ], limit=1)
            if leave:
                raise ValidationError(_(
                    'الطبيب %(doctor)s في إجازة من %(frm)s إلى %(to)s'
                    ' — لا يمكن حجز موعد في هذه الفترة.',
                    doctor=doctor.name,
                    frm=leave.date_from, to=leave.date_to))
            if not Schedule.search_count(
                    [('doctor_id', '=', doctor.id)]):
                continue  # no schedule configured: unrestricted
            periods = Schedule.search([
                ('doctor_id', '=', doctor.id),
                ('weekday', '=', str(local_start.weekday())),
            ])
            start_h = local_start.hour + local_start.minute / 60.0 \
                + local_start.second / 3600.0
            end_h = local_end.hour + local_end.minute / 60.0 \
                + local_end.second / 3600.0
            if local_end.date() != local_start.date():
                end_h += 24.0
            if not any(p.hour_from <= start_h and end_h <= p.hour_to
                       for p in periods):
                raise ValidationError(_(
                    'هذا الموعد خارج دوام الطبيب %(doctor)s في هذا '
                    'اليوم. راجع جدول الدوام من إعدادات العيادة.',
                    doctor=doctor.name))

    # -- Receptionist workflow (state buttons) -------------------------
    def action_confirm(self):
        self.write({'state': 'confirmed'})

    def action_arrive(self):
        self.write({'state': 'arrived'})
        self._assign_queue_no()

    def action_no_show(self):
        self.write({'state': 'no_show'})

    def action_done(self):
        self.write({'state': 'done'})

    def action_cancel(self):
        self.write({'state': 'cancelled'})

    def action_reset_booked(self):
        self.write({'state': 'booked'})

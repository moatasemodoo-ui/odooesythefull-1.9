# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class EsyClinicPatient(models.Model):
    """Clinic patient (المرضى).

    Mirrors the Patients table of the clinic appointment design:
    a patient may hold several appointments (1:M).

    Stage 1 (19.0.3.0.0): the patient file gains a serial file
    number (CL-0001…), birth date with a computed age, and gender.
    The phone is the practical lookup key in this market, so the
    form warns (never blocks) when another patient already carries
    the same phone — families legitimately share one number.
    """

    _name = 'esy.clinic.patient'
    _description = 'مريض العيادة'
    _order = 'name'

    name = fields.Char(string='اسم المريض', required=True)
    phone = fields.Char(string='رقم الهاتف', required=True, index=True)
    file_no = fields.Char(
        string='رقم الملف', readonly=True, copy=False, index=True,
        help='رقم تسلسلي تلقائي لملف المريض (CL-0001…).')
    birth_date = fields.Date(string='تاريخ الميلاد')
    age = fields.Integer(string='العمر', compute='_compute_age')
    gender = fields.Selection(
        [('male', 'ذكر'), ('female', 'أنثى')], string='الجنس')
    allergies = fields.Text(
        string='الحساسية',
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager',
        help='حساسية معروفة (أدوية/أطعمة) — تظهر للطبيب في الزيارة.')
    chronic_diseases = fields.Text(
        string='أمراض مزمنة',
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager')
    visit_ids = fields.One2many(
        'esy.clinic.visit', 'patient_id', string='الزيارات')
    visit_count = fields.Integer(
        string='عدد الزيارات', compute='_compute_visit_count')
    attachment_ids = fields.Many2many(
        'ir.attachment', string='المرفقات',
        help='تحاليل وأشعة وتقارير خارجية خاصة بالمريض.')
    partner_id = fields.Many2one(
        'res.partner', string='شريك المحاسبة', copy=False,
        help='سجل الشريك المرتبط في المحاسبة؛ تُنشأ عليه فواتير '
             'المريض ودفعاته وكشف حسابه. يُنشأ تلقائيًا عند الحاجة.')
    amount_due = fields.Float(
        string='رصيد مستحق', compute='_compute_amount_due',
        search='_search_amount_due',
        help='مجموع المتبقي من فواتير المريض المرحّلة غير المسددة.')

    def _ensure_partner(self):
        """Return the patient's accounting partner, creating it
        (as a customer) on first use — stage 3 link."""
        self.ensure_one()
        if not self.partner_id:
            Partner = self.env['res.partner']
            vals = {
                'name': self.name,
                'phone': self.phone,
                'customer_rank': 1,
            }
            # purchase_stock (installed on production) makes
            # res.partner.group_rfq required; its default lambda
            # returns nothing inside a migration registry, which
            # killed the 19.0.5.0.0 upgrade. Set the field's first
            # selection value explicitly whenever no default
            # resolves — a no-op where the default works.
            field = Partner._fields.get('group_rfq')
            if field is not None:
                resolved = Partner.default_get(
                    ['group_rfq']).get('group_rfq')
                selection = getattr(field, 'selection', None)
                if not resolved and selection:
                    vals['group_rfq'] = selection[0][0]
            self.partner_id = Partner.create(vals)
        return self.partner_id

    def _compute_amount_due(self):
        Move = self.env['account.move']
        for patient in self:
            if patient.partner_id:
                moves = Move.search([
                    ('partner_id', '=', patient.partner_id.id),
                    ('move_type', '=', 'out_invoice'),
                    ('state', '=', 'posted'),
                    ('payment_state', 'in', ('not_paid', 'partial')),
                ])
                patient.amount_due = sum(
                    moves.mapped('amount_residual'))
            else:
                patient.amount_due = 0.0

    def _search_amount_due(self, operator, value):
        moves = self.env['account.move'].search([
            ('move_type', '=', 'out_invoice'),
            ('state', '=', 'posted'),
            ('payment_state', 'in', ('not_paid', 'partial')),
            ('amount_residual', operator, value),
        ])
        return [('partner_id', 'in', moves.mapped('partner_id').ids)]

    def action_open_statement(self):
        """Open the patient's accounting partner — invoices,
        payments and the customer statement live there."""
        self.ensure_one()
        partner = self._ensure_partner()
        return {
            'type': 'ir.actions.act_window',
            'name': 'كشف حساب المريض',
            'res_model': 'res.partner',
            'view_mode': 'form',
            'res_id': partner.id,
        }
    appointment_ids = fields.One2many(
        'esy.clinic.appointment', 'patient_id', string='المواعيد')
    appointment_count = fields.Integer(
        string='عدد المواعيد', compute='_compute_appointment_count')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('file_no'):
                vals['file_no'] = self.env['ir.sequence'].next_by_code(
                    'esy.clinic.patient') or '/'
        records = super().create(vals_list)
        for patient in records:
            patient._ensure_partner()
        return records

    @api.depends('birth_date')
    def _compute_age(self):
        today = fields.Date.today()
        for patient in self:
            if patient.birth_date:
                born = patient.birth_date
                patient.age = today.year - born.year - (
                    (today.month, today.day) < (born.month, born.day))
            else:
                patient.age = 0

    @api.onchange('phone')
    def _onchange_phone_warn_duplicate(self):
        if not self.phone:
            return
        domain = [('phone', '=', self.phone.strip())]
        if self._origin:
            domain.append(('id', '!=', self._origin.id))
        dup = self.search(domain, limit=1)
        if dup:
            return {'warning': {
                'title': _('مريض مكرر محتمل'),
                'message': _(
                    'يوجد مريض آخر بنفس رقم الهاتف: %(name)s '
                    '(ملف %(file)s). تحقق قبل الحفظ — قد يكون المريض '
                    'نفسه أو فردًا من عائلته يشاركه الرقم.',
                    name=dup.name, file=dup.file_no or '—'),
            }}

    @api.onchange('name', 'birth_date')
    def _onchange_name_birth_warn_duplicate(self):
        if not self.name or not self.birth_date:
            return
        domain = [('name', '=', self.name.strip()),
                  ('birth_date', '=', self.birth_date)]
        if self._origin:
            domain.append(('id', '!=', self._origin.id))
        dup = self.search(domain, limit=1)
        if dup:
            return {'warning': {
                'title': _('مريض مكرر محتمل'),
                'message': _(
                    'يوجد مريض بنفس الاسم وتاريخ الميلاد: %(name)s '
                    '(ملف %(file)s، هاتف %(phone)s). تحقق قبل الحفظ.',
                    name=dup.name, file=dup.file_no or '—',
                    phone=dup.phone or '—'),
            }}

    def _compute_visit_count(self):
        for patient in self:
            patient.visit_count = len(patient.visit_ids)

    def action_open_visits(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'زيارات المريض',
            'res_model': 'esy.clinic.visit',
            'view_mode': 'list,form',
            'domain': [('patient_id', '=', self.id)],
            'context': {'default_patient_id': self.id},
        }

    def _compute_appointment_count(self):
        for patient in self:
            patient.appointment_count = len(patient.appointment_ids)

    def action_open_appointments(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': 'مواعيد المريض',
            'res_model': 'esy.clinic.appointment',
            'view_mode': 'list,form,calendar',
            'domain': [('patient_id', '=', self.id)],
            'context': {'default_patient_id': self.id},
        }

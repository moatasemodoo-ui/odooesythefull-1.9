# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import UserError


class EsyClinicVisit(models.Model):
    """Clinic visit / encounter (الزيارة — الكشف).

    Stage 2 (19.0.4.0.0) of the clinic completion plan. A visit is
    the clinical record of one encounter: it is usually opened from
    an arrived appointment (which it then completes), but it can
    also be created standalone (walk-in seen without registration).

    Follow-ups (العودات), owner design: a follow-up is a visit of
    type «مراجعة» linked to its original visit via origin_visit_id,
    priced by its own service in stage 3. The loop is closed by
    followup_date — the return date the doctor sets when finishing
    a visit — and the «عودات مستحقة» recall list: done visits whose
    followup_date has arrived and that still have no follow-up
    visit (followup_satisfied).

    Clinical privacy (research amendment): diagnosis and the
    doctor's notes carry field-level groups — doctors and the
    clinic manager only; reception never sees them.
    """

    _name = 'esy.clinic.visit'
    _description = 'زيارة العيادة'
    _order = 'date desc'

    name = fields.Char(
        string='الزيارة', compute='_compute_name', store=True)
    ref = fields.Char(
        string='رقم الزيارة', readonly=True, copy=False, index=True)
    appointment_id = fields.Many2one(
        'esy.clinic.appointment', string='الموعد المرتبط',
        ondelete='set null', index=True)
    patient_id = fields.Many2one(
        'esy.clinic.patient', string='المريض', required=True,
        ondelete='restrict', index=True)
    doctor_id = fields.Many2one(
        'esy.clinic.doctor', string='الطبيب', required=True,
        ondelete='restrict', index=True)
    date = fields.Datetime(
        string='تاريخ الزيارة', required=True,
        default=fields.Datetime.now)
    visit_type = fields.Selection(
        [('first', 'كشف'), ('followup', 'مراجعة')],
        string='نوع الزيارة', default='first', required=True)
    origin_visit_id = fields.Many2one(
        'esy.clinic.visit', string='الزيارة الأصلية',
        ondelete='set null', index=True,
        help='للمراجعات: الزيارة الأولى التي تعود إليها هذه المراجعة.')
    followup_visit_ids = fields.One2many(
        'esy.clinic.visit', 'origin_visit_id', string='زيارات المراجعة')
    state = fields.Selection(
        [('draft', 'جارية'), ('done', 'مكتملة')],
        string='الحالة', default='draft', required=True)
    complaint = fields.Text(string='الشكوى الرئيسية')
    diagnosis = fields.Text(
        string='التشخيص',
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager')
    notes = fields.Text(
        string='ملاحظات الطبيب',
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager')
    bp = fields.Char(string='ضغط الدم')
    temperature = fields.Float(string='الحرارة')
    pulse = fields.Integer(string='النبض')
    weight = fields.Float(string='الوزن (كجم)')
    patient_allergies = fields.Text(
        related='patient_id.allergies', string='حساسية المريض',
        readonly=True,
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager')
    patient_chronic = fields.Text(
        related='patient_id.chronic_diseases',
        string='أمراض مزمنة', readonly=True,
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager')
    followup_date = fields.Date(
        string='تاريخ العودة المخطط',
        help='يحدده الطبيب عند إكمال الزيارة: متى يجب أن يرجع '
             'المريض للمراجعة. تظهر الزيارة في قائمة «عودات مستحقة» '
             'عند حلول التاريخ ما لم تُنشأ مراجعة.')
    followup_satisfied = fields.Boolean(
        string='تمت العودة', compute='_compute_followup_satisfied',
        store=True)
    prescription_ids = fields.One2many(
        'esy.clinic.prescription', 'visit_id', string='الوصفات',
        groups='esy_clinic.group_esy_clinic_doctor,'
               'esy_clinic.group_esy_clinic_manager')
    # -- Stage 3 (19.0.5.0.0): services, invoicing, payments ---------
    line_ids = fields.One2many(
        'esy.clinic.visit.line', 'visit_id', string='الخدمات')
    discount_percent = fields.Float(
        string='خصم %',
        groups='esy_clinic.group_esy_clinic_manager',
        help='الخصم صلاحية مدير العيادة فقط، ويظهر في التقارير.')
    amount_subtotal = fields.Float(
        string='المجموع قبل الخصم', compute='_compute_amounts',
        store=True)
    amount_total = fields.Float(
        string='الإجمالي', compute='_compute_amounts', store=True)
    invoice_id = fields.Many2one(
        'account.move', string='الفاتورة', readonly=True, copy=False)
    amount_paid = fields.Float(
        string='المدفوع', compute='_compute_payment_amounts')
    amount_residual = fields.Float(
        string='المتبقي', compute='_compute_payment_amounts')

    @api.depends('line_ids.price_subtotal', 'discount_percent')
    def _compute_amounts(self):
        for visit in self:
            subtotal = sum(visit.line_ids.mapped('price_subtotal'))
            visit.amount_subtotal = subtotal
            visit.amount_total = subtotal * (
                1.0 - (visit.discount_percent or 0.0) / 100.0)

    @api.depends('invoice_id', 'invoice_id.state',
                 'invoice_id.amount_total', 'invoice_id.amount_residual',
                 'amount_total')
    def _compute_payment_amounts(self):
        for visit in self:
            move = visit.invoice_id
            if move and move.state == 'posted':
                visit.amount_paid = \
                    move.amount_total - move.amount_residual
                visit.amount_residual = move.amount_residual
            elif move:
                visit.amount_paid = 0.0
                visit.amount_residual = move.amount_total
            else:
                visit.amount_paid = 0.0
                visit.amount_residual = visit.amount_total

    def _default_service(self):
        """The service seeded as the visit's first line, if any:
        a doctor-specific service of the visit's kind wins over a
        generic one."""
        Service = self.env['esy.clinic.service']
        service = Service.search([
            ('kind', '=', self.visit_type),
            ('doctor_id', '=', self.doctor_id.id),
        ], limit=1)
        if not service:
            service = Service.search([
                ('kind', '=', self.visit_type),
                ('doctor_id', '=', False),
            ], limit=1)
        return service

    @api.depends('ref', 'patient_id', 'date')
    def _compute_name(self):
        for visit in self:
            parts = [visit.ref or '', visit.patient_id.name or '']
            label = ' — '.join(p for p in parts if p)
            visit.name = label or 'زيارة جديدة'

    @api.depends('followup_visit_ids')
    def _compute_followup_satisfied(self):
        for visit in self:
            visit.followup_satisfied = bool(visit.followup_visit_ids)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('ref'):
                vals['ref'] = self.env['ir.sequence'].next_by_code(
                    'esy.clinic.visit') or '/'
        records = super().create(vals_list)
        for visit in records:
            if not visit.line_ids:
                service = visit._default_service()
                if service:
                    self.env['esy.clinic.visit.line'].create({
                        'visit_id': visit.id,
                        'service_id': service.id,
                    })
        return records

    # -- Workflow ------------------------------------------------------
    def action_done(self):
        self.write({'state': 'done'})

    def action_reopen(self):
        self.write({'state': 'draft'})

    def action_book_followup(self):
        """Book the follow-up appointment on the planned return date.

        Creates an appointment for followup_date (or today when no
        date was planned) carrying followup_for_visit_id, so the
        visit opened from it inherits the مراجعة link automatically.
        """
        self.ensure_one()
        when = self.followup_date or fields.Date.today()
        appt = self.env['esy.clinic.appointment'].create({
            'patient_id': self.patient_id.id,
            'doctor_id': self.doctor_id.id,
            'date_start': '%s 09:00:00' % fields.Date.to_string(when),
            'followup_for_visit_id': self.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': 'موعد العودة',
            'res_model': 'esy.clinic.appointment',
            'view_mode': 'form',
            'res_id': appt.id,
        }

    def action_create_followup_visit(self):
        """Open the follow-up visit right now (patient is here)."""
        self.ensure_one()
        visit = self.create({
            'patient_id': self.patient_id.id,
            'doctor_id': self.doctor_id.id,
            'visit_type': 'followup',
            'origin_visit_id': self.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': 'زيارة مراجعة',
            'res_model': 'esy.clinic.visit',
            'view_mode': 'form',
            'res_id': visit.id,
        }

    # -- Stage 3: invoicing & payments ---------------------------------
    def _create_invoice_record(self):
        """Build the (draft) customer invoice from the visit lines
        in the EXISTING accounting — no parallel clinic ledger."""
        self.ensure_one()
        if self.invoice_id:
            return self.invoice_id
        if self.state != 'done':
            raise UserError(_(
                'أكمل الزيارة أولًا ثم أنشئ الفاتورة — الفوترة عند '
                'إكمال الزيارة.'))
        if not self.line_ids:
            raise UserError(_(
                'لا توجد خدمات على الزيارة — أضف خدمة واحدة على '
                'الأقل قبل الفوترة.'))
        partner = self.patient_id._ensure_partner()
        lines = []
        for line in self.line_ids:
            product = line.service_id.product_id
            lines.append((0, 0, {
                'product_id': product.id if product else False,
                'name': line.name or line.service_id.name,
                'quantity': line.quantity,
                'price_unit': line.price_unit,
                'discount': self.discount_percent or 0.0,
            }))
        move = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'invoice_date': fields.Date.today(),
            'invoice_origin': self.ref,
            'esy_clinic_visit_id': self.id,
            'invoice_line_ids': lines,
        })
        self.invoice_id = move
        return move

    def action_create_invoice(self):
        move = self._create_invoice_record()
        return {
            'type': 'ir.actions.act_window',
            'name': 'فاتورة الزيارة',
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': move.id,
        }

    def action_cashier_collect(self):
        """One-step desk path (default mode): create the invoice,
        post it, and collect its full amount in the clinic's cash
        journal. In 'draft' settings mode it stops at the draft
        for review. Partial later payments use the standard
        register-payment action on the invoice."""
        self.ensure_one()
        move = self._create_invoice_record()
        mode = self.env['ir.config_parameter'].sudo().get_param(
            'esy_clinic.invoice_mode', 'one_step')
        if mode != 'draft':
            if move.state == 'draft':
                move.action_post()
            if move.amount_residual > 0:
                Journal = self.env['account.journal']
                journal = Journal.search([
                    ('type', '=', 'cash'),
                    ('company_id', '=', move.company_id.id),
                ], limit=1) or Journal.search([
                    ('type', '=', 'bank'),
                    ('company_id', '=', move.company_id.id),
                ], limit=1)
                if not journal:
                    raise UserError(_(
                        'لا يوجد دفتر يومية نقدي أو بنكي للشركة — '
                        'عرّفه من المحاسبة أولًا ثم أعد التحصيل.'))
                register = self.env['account.payment.register'] \
                    .with_context(
                        active_model='account.move',
                        active_ids=move.ids).create({
                            'journal_id': journal.id,
                            'payment_date': fields.Date.today(),
                        })
                register.action_create_payments()
                getter = getattr(move, '_get_reconciled_payments', None)
                if getter:
                    getter().write({'esy_clinic_visit_id': self.id})
        return {
            'type': 'ir.actions.act_window',
            'name': 'فاتورة الزيارة',
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': move.id,
        }

    def action_open_invoice(self):
        self.ensure_one()
        if not self.invoice_id:
            return self.action_create_invoice()
        return {
            'type': 'ir.actions.act_window',
            'name': 'فاتورة الزيارة',
            'res_model': 'account.move',
            'view_mode': 'form',
            'res_id': self.invoice_id.id,
        }

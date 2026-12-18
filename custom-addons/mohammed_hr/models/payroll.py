from datetime import timedelta

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

class MhrPayrollBatch(models.Model):
    _name = "mhr.payroll.batch"
    _description = "Payroll Batch"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_from desc, id desc"

    name = fields.Char(required=True, copy=False, default="جديد", tracking=True)
    date_from = fields.Date(required=True, default=lambda self: fields.Date.start_of(fields.Date.today(), "month"))
    date_to = fields.Date(required=True, default=lambda self: fields.Date.end_of(fields.Date.today(), "month"))
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    employee_ids = fields.Many2many("hr.employee", string="الموظفون", domain="[(\'company_id\', \'=\', company_id)]")
    payslip_ids = fields.One2many("mhr.payslip", "batch_id", string="كشوف الرواتب")
    state = fields.Selection([("draft", "مسودة"), ("generated", "تم الإنشاء"), ("confirmed", "معتمد"), ("done", "مكتمل")], default="draft", tracking=True)
    total_net = fields.Monetary(compute="_compute_total", currency_field="currency_id")
    currency_id = fields.Many2one(related="company_id.currency_id")

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "جديد") == "جديد":
                vals["name"] = self.env["ir.sequence"].next_by_code("mhr.payroll.batch") or "مسير رواتب"
        return super().create(vals_list)

    @api.depends("payslip_ids.net_amount")
    def _compute_total(self):
        for rec in self:
            rec.total_net = sum(rec.payslip_ids.mapped("net_amount"))

    def action_generate(self):
        for batch in self:
            if batch.payslip_ids:
                raise UserError(_("يوجد كشوف منشأة لهذا المسير بالفعل."))
            employees = batch.employee_ids or self.env["hr.employee"].search([("company_id", "=", batch.company_id.id), ("active", "=", True)])
            if not employees:
                raise UserError(_("لا يوجد موظفون لإنشاء المسير."))
            for employee in employees:
                self.env["mhr.payslip"].create({"batch_id": batch.id, "employee_id": employee.id, "date_from": batch.date_from, "date_to": batch.date_to})
            batch.state = "generated"

    def action_confirm(self):
        for batch in self:
            if not batch.payslip_ids:
                raise UserError(_("أنشئ كشوف الرواتب أولاً."))
            for slip in batch.payslip_ids.filtered(lambda s: s.state == "draft"):
                slip.action_confirm()
            batch.state = "confirmed"

class MhrPayslip(models.Model):
    _name = "mhr.payslip"
    _description = "Employee Payslip"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_to desc, id desc"

    name = fields.Char(required=True, copy=False, default="جديد", tracking=True)
    batch_id = fields.Many2one("mhr.payroll.batch", ondelete="restrict")
    employee_id = fields.Many2one("hr.employee", required=True, tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date_from = fields.Date(required=True)
    date_to = fields.Date(required=True)
    wage = fields.Monetary(string="الراتب الأساسي", currency_field="currency_id")
    allowance = fields.Monetary(string="البدلات", currency_field="currency_id")
    reward_amount = fields.Monetary(compute="_compute_amounts", store=True, currency_field="currency_id")
    penalty_amount = fields.Monetary(compute="_compute_amounts", store=True, currency_field="currency_id")
    absence_amount = fields.Monetary(compute="_compute_amounts", store=True, currency_field="currency_id")
    # (أ) خصم الإجازة بدون أجر: أيام الإجازات المعتمدة (state = validate)
    # من الأنواع المفعّل فيها mhr_deduct_from_salary (انظر models/leave.py
    # و data/leave_types.xml: نوع "إجازة بدون أجر") المتداخلة مع فترة الكشف،
    # مضروبة في الراتب الشهري / 30. الإجازة المتداخلة جزئياً مع الفترة
    # تُحتسب بنسبة تداخلها (أيام التداخل / أيام الإجازة الكلية ×
    # number_of_days). سطر خصم موثّق: unpaid_leave_ids تسرد الإجازات
    # المحتسبة، ويظهر المبلغ في القيد المحاسبي عند الاعتماد.
    # الخصم اختياري في كل كشف: لا يُحتسب إلا عندما يكون خيار الكشف
    # mhr_apply_unpaid_leave_deduction مفعّلاً (افتراضياً مفعّل) مع خيار
    # نوع الإجازة mhr_deduct_from_salary؛ وعند إيقاف خيار الكشف تكون
    # الأيام والمبلغ صفراً ولا تُسرد أي إجازة محتسبة.
    mhr_apply_unpaid_leave_deduction = fields.Boolean(
        string="تطبيق خصم الإجازة بدون أجر",
        default=True,
        help="عند تفعيله يُحتسب خصم الإجازة بدون أجر في هذا الكشف (الراتب الشهري / 30 × الأيام) للإجازات من الأنواع المفعّل فيها «تخصم من الراتب». عند إيقافه لا يُطبَّق أي خصم في هذا الكشف.",
    )
    unpaid_leave_days = fields.Float(compute="_compute_unpaid_leave", store=True, string="أيام الإجازة بدون أجر", help="مجموع أيام الإجازات المعتمدة بدون أجر المتداخلة مع فترة الكشف، بعد تنسيب الإجازات المتداخلة جزئياً.")
    unpaid_leave_amount = fields.Monetary(compute="_compute_unpaid_leave", store=True, currency_field="currency_id", string="خصم الإجازة بدون أجر", help="الراتب الشهري / 30 × أيام الإجازة بدون أجر. يُخصم من صافي الراتب.")
    unpaid_leave_ids = fields.Many2many("hr.leave", string="إجازات بدون أجر المحتسبة", compute="_compute_unpaid_leave", store=True, help="الإجازات المعتمدة بدون أجر التي احتُسب خصمها في هذا الكشف.")
    # (ب) ملخص الحضور للفترة — حقول عرض فقط (لا خصم مالي تلقائي):
    # أيام الحضور = أيام مميزة لها تسجيل دخول؛ أيام الغياب = أيام العمل
    # المتوقعة حسب تقويم الموظف ناقص أيام الحضور (صفر عند غياب التقويم
    # لأنه لا يمكن تحديد أيام العمل المتوقعة)؛ أيام/دقائق التأخير من
    # mhr_late_minutes الموروث في hr.attendance (انظر models/attendance.py).
    # أي خصم مالي للتأخير/الغياب يبقى يدوياً عبر mhr.adjustment معتمد
    # (kind = absence/late مع deduction_amount) — لا توجد سياسة خصم
    # تلقائي معتمدة، فلم تُخترع معادلة تأخير.
    attendance_present_days = fields.Float(compute="_compute_attendance", store=True, string="أيام الحضور", help="عدد الأيام المميزة التي سجّل فيها الموظف دخولاً خلال فترة الكشف.")
    attendance_absence_days = fields.Float(compute="_compute_attendance", store=True, string="أيام الغياب (حسب الحضور)", help="أيام العمل المتوقعة حسب تقويم الموظف خلال الفترة ناقص أيام الحضور. صفر عند غياب التقويم.")
    attendance_late_days = fields.Integer(compute="_compute_attendance", store=True, string="أيام التأخير", help="عدد أيام الحضور التي تجاوز فيها وقت الدخول بداية الدوام (mhr_late_minutes أكبر من صفر).")
    attendance_late_minutes = fields.Integer(compute="_compute_attendance", store=True, string="مجموع دقائق التأخير", help="مجموع mhr_late_minutes لكل تسجيلات الحضور خلال فترة الكشف.")
    loan_amount = fields.Monetary(compute="_compute_amounts", store=True, currency_field="currency_id")
    gross_amount = fields.Monetary(compute="_compute_amounts", store=True, currency_field="currency_id")
    net_amount = fields.Monetary(compute="_compute_amounts", store=True, currency_field="currency_id")
    adjustment_ids = fields.One2many("mhr.adjustment", "payslip_id", string="المكافآت والجزاءات")
    installment_ids = fields.One2many("mhr.loan.installment", "payslip_id", string="أقساط السلف")
    state = fields.Selection([("draft", "مسودة"), ("confirmed", "معتمد"), ("paid", "تم التسليم"), ("cancel", "ملغى")], default="draft", tracking=True)
    accrual_move_id = fields.Many2one("account.move", string="قيد استحقاق الراتب", readonly=True, copy=False)
    payment_move_id = fields.Many2one("account.move", string="قيد تسليم الراتب", readonly=True, copy=False)
    paid_date = fields.Date(readonly=True, tracking=True)
    paid_by = fields.Many2one("res.users", readonly=True, tracking=True)
    receipt_reference = fields.Char(string="مرجع التسليم", tracking=True)
    notes = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "جديد") == "جديد":
                vals["name"] = self.env["ir.sequence"].next_by_code("mhr.payslip") or "كشف راتب"
        records = super().create(vals_list)
        for rec in records:
            rec._prepare_inputs()
        return records

    def _prepare_inputs(self):
        for rec in self:
            rec.wage = rec.employee_id.mhr_monthly_wage
            rec.allowance = rec.employee_id.mhr_monthly_allowance
            # Attach approved adjustments for the period; do not overwrite records already assigned elsewhere.
            adjustments = self.env["mhr.adjustment"].search([("employee_id", "=", rec.employee_id.id), ("state", "=", "approved"), ("date", ">=", rec.date_from), ("date", "<=", rec.date_to), ("payslip_id", "=", False)])
            adjustments.write({"payslip_id": rec.id})
            installments = self.env["mhr.loan.installment"].search([("employee_id", "=", rec.employee_id.id), ("state", "=", "pending"), ("due_date", "<=", rec.date_to), ("loan_id.state", "=", "disbursed"), ("payslip_id", "=", False)])
            installments.write({"payslip_id": rec.id})

    @api.depends("employee_id", "date_from", "date_to", "wage", "mhr_apply_unpaid_leave_deduction")
    def _compute_unpaid_leave(self):
        for rec in self:
            leaves = self.env["hr.leave"]
            days = 0.0
            if rec.mhr_apply_unpaid_leave_deduction and rec.employee_id and rec.date_from and rec.date_to:
                leaves = self.env["hr.leave"].search([
                    ("employee_id", "=", rec.employee_id.id),
                    ("state", "=", "validate"),
                    ("holiday_status_id.mhr_deduct_from_salary", "=", True),
                    ("request_date_from", "<=", rec.date_to),
                    ("request_date_to", ">=", rec.date_from),
                ])
                for leave in leaves:
                    days += rec._mhr_unpaid_leave_overlap_days(leave)
            rec.unpaid_leave_ids = leaves
            rec.unpaid_leave_days = days
            rec.unpaid_leave_amount = round((rec.wage or 0.0) / 30.0 * days, 2) if days else 0.0

    def _mhr_unpaid_leave_overlap_days(self, leave):
        """Prorated unpaid days of one leave inside this payslip period.

        number_of_days is scaled by (overlapping calendar days /
        total calendar days of the leave) so a leave straddling the
        period boundary deducts only its in-period part.
        """
        if not leave.request_date_from or not leave.request_date_to:
            return 0.0
        total = (leave.request_date_to - leave.request_date_from).days + 1
        overlap = (
            min(leave.request_date_to, self.date_to)
            - max(leave.request_date_from, self.date_from)
        ).days + 1
        if total <= 0 or overlap <= 0:
            return 0.0
        return leave.number_of_days * overlap / total

    @api.depends("employee_id", "date_from", "date_to")
    def _compute_attendance(self):
        for rec in self:
            present_dates = set()
            late_dates = set()
            late_minutes = 0
            expected_days = 0
            if rec.employee_id and rec.date_from and rec.date_to:
                start = fields.Datetime.to_datetime(rec.date_from)
                end = fields.Datetime.to_datetime(rec.date_to) + timedelta(days=1)
                attendances = self.env["hr.attendance"].search([
                    ("employee_id", "=", rec.employee_id.id),
                    ("check_in", ">=", start),
                    ("check_in", "<", end),
                ])
                for att in attendances:
                    if not att.check_in:
                        continue
                    day = att.check_in.date()
                    present_dates.add(day)
                    if att.mhr_late_minutes > 0:
                        late_dates.add(day)
                    late_minutes += att.mhr_late_minutes or 0
                calendar = rec.employee_id.resource_calendar_id
                if calendar:
                    weekdays = {a.dayofweek for a in calendar.attendance_ids}
                    day = rec.date_from
                    while day <= rec.date_to:
                        if str(day.weekday()) in weekdays:
                            expected_days += 1
                        day += timedelta(days=1)
            rec.attendance_present_days = float(len(present_dates))
            rec.attendance_late_days = len(late_dates)
            rec.attendance_late_minutes = late_minutes
            rec.attendance_absence_days = float(max(expected_days - len(present_dates), 0))

    @api.depends("wage", "allowance", "adjustment_ids.amount", "adjustment_ids.days", "adjustment_ids.deduction_amount", "adjustment_ids.kind", "installment_ids.amount", "adjustment_ids.state", "installment_ids.state", "unpaid_leave_amount")
    def _compute_amounts(self):
        for rec in self:
            rewards = sum(rec.adjustment_ids.filtered(lambda a: a.kind == "reward").mapped("amount"))
            penalties = sum(rec.adjustment_ids.filtered(lambda a: a.kind == "penalty").mapped("amount")) + sum(rec.adjustment_ids.filtered(lambda a: a.kind in ("absence", "late")).mapped("deduction_amount"))
            # Absence and lateness quantities are displayed for review; the administrator enters their monetary deduction as a penalty adjustment.
            absence = sum(rec.adjustment_ids.filtered(lambda a: a.kind in ("absence", "late")).mapped("days"))
            loans = sum(rec.installment_ids.filtered(lambda i: i.state == "pending").mapped("amount"))
            gross = rec.wage + rec.allowance + rewards
            rec.reward_amount = rewards
            rec.penalty_amount = penalties
            rec.absence_amount = absence
            rec.loan_amount = loans
            rec.gross_amount = gross
            rec.net_amount = max(gross - penalties - loans - rec.unpaid_leave_amount, 0.0)

    def action_confirm(self):
        for rec in self:
            if rec.state != "draft":
                continue
            company = rec.company_id
            required = [company.mhr_salary_expense_account_id, company.mhr_salary_payable_account_id, company.mhr_loan_account_id, company.mhr_payroll_journal_id]
            if not all(required):
                raise UserError(_("أكمل إعداد حساب مصروف الرواتب، الرواتب المستحقة، السلف، ودفتر اليومية في إعدادات الشركة."))
            if rec.penalty_amount and not company.mhr_penalty_account_id:
                raise UserError(_("حدد حساب الجزاءات في إعدادات Mohammed HR قبل اعتماد هذا الكشف."))
            journal = company.mhr_payroll_journal_id
            lines = []
            base_and_allowance = rec.wage + rec.allowance
            if base_and_allowance:
                lines.append((0, 0, {"name": rec.name + " - رواتب وبدلات", "account_id": company.mhr_salary_expense_account_id.id, "debit": base_and_allowance, "credit": 0}))
            if rec.reward_amount:
                reward_account = company.mhr_reward_account_id or company.mhr_salary_expense_account_id
                lines.append((0, 0, {"name": rec.name + " - مكافآت", "account_id": reward_account.id, "debit": rec.reward_amount, "credit": 0}))
            if rec.penalty_amount:
                lines.append((0, 0, {"name": rec.name + " - جزاءات", "account_id": company.mhr_penalty_account_id.id, "debit": 0, "credit": rec.penalty_amount}))
            if rec.unpaid_leave_amount:
                # خصم إجازة بدون أجر: تخفيض لمصروف الرواتب (دائن على حساب
                # مصروف الرواتب نفسه)، لا إيراد جزاءات — فالموظف لم يستحق
                # أجر هذه الأيام أصلاً. بهذا يبقى القيد متوازناً:
                # مدين (راتب+بدلات+مكافآت) = دائن (جزاءات+خصم بدون أجر+
                # أقساط+صافي مستحق).
                lines.append((0, 0, {"name": rec.name + " - خصم إجازة بدون أجر (%s أيام)" % rec.unpaid_leave_days, "account_id": company.mhr_salary_expense_account_id.id, "debit": 0, "credit": rec.unpaid_leave_amount}))
            if rec.loan_amount:
                lines.append((0, 0, {"name": rec.name + " - أقساط سلف", "account_id": company.mhr_loan_account_id.id, "debit": 0, "credit": rec.loan_amount}))
            if rec.net_amount:
                lines.append((0, 0, {"name": rec.name + " - صافي مستحق", "account_id": company.mhr_salary_payable_account_id.id, "debit": 0, "credit": rec.net_amount}))
            move = self.env["account.move"].create({"move_type": "entry", "date": rec.date_to, "journal_id": journal.id, "ref": rec.name, "line_ids": lines})
            move.action_post()
            rec.accrual_move_id = move.id
            rec.adjustment_ids.filtered(lambda a: a.state == "approved").write({"state": "applied"})
            rec.installment_ids.filtered(lambda i: i.state == "pending").write({"state": "deducted"})
            rec.state = "confirmed"

    def action_mark_paid(self):
        for rec in self:
            if rec.state != "confirmed":
                raise UserError(_("يجب اعتماد كشف الراتب قبل تسجيل التسليم."))
            company = rec.company_id
            journal = company.mhr_payroll_journal_id
            bank_account = journal.default_account_id if journal else False
            if not bank_account:
                raise UserError(_("حدد الحساب الافتراضي لدفتر اليومية المستخدم في تسليم الرواتب."))
            if rec.net_amount:
                move = self.env["account.move"].create({"move_type": "entry", "date": fields.Date.context_today(rec), "journal_id": journal.id, "ref": _("تسليم راتب: %s") % rec.name, "line_ids": [(0, 0, {"name": rec.name, "account_id": company.mhr_salary_payable_account_id.id, "debit": rec.net_amount, "credit": 0}), (0, 0, {"name": rec.name, "account_id": bank_account.id, "debit": 0, "credit": rec.net_amount})]})
                move.action_post()
                rec.payment_move_id = move.id
            rec.write({"state": "paid", "paid_date": fields.Date.context_today(rec), "paid_by": self.env.user.id})
            rec.message_post(body=_("تم تسجيل تسليم الراتب بواسطة %s بتاريخ %s") % (self.env.user.name, rec.paid_date))

    def action_cancel(self):
        for rec in self:
            if rec.accrual_move_id or rec.payment_move_id:
                raise UserError(_("لا يمكن إلغاء كشف مرتبط بقيود محاسبية؛ اعكس القيود أولاً."))
            rec.adjustment_ids.write({"state": "approved", "payslip_id": False})
            rec.installment_ids.write({"state": "pending", "payslip_id": False})
            rec.state = "cancel"

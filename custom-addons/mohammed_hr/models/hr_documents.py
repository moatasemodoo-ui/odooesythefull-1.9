from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

class MhrLoan(models.Model):
    _name = "mhr.loan"
    _description = "Employee Advance / Loan"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(string="رقم السلفة", required=True, copy=False, default="جديد", tracking=True)
    employee_id = fields.Many2one("hr.employee", required=True, tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True, readonly=True)
    currency_id = fields.Many2one(related="company_id.currency_id", readonly=True)
    date = fields.Date(default=fields.Date.context_today, required=True, tracking=True)
    amount = fields.Monetary(required=True, currency_field="currency_id", tracking=True)
    repayment_method = fields.Selection([("fixed", "قسط ثابت"), ("flexible", "أقساط مرنة")], default="fixed", required=True)
    installment_count = fields.Integer(string="عدد الأشهر", default=1)
    installment_amount = fields.Monetary(string="القسط الشهري", currency_field="currency_id")
    notes = fields.Text(string="ملاحظات")
    state = fields.Selection([("draft", "مسودة"), ("approved", "معتمدة"), ("disbursed", "تم الصرف"), ("closed", "مغلقة"), ("cancel", "ملغاة")], default="draft", tracking=True)
    installment_ids = fields.One2many("mhr.loan.installment", "loan_id", string="جدول الأقساط")
    balance = fields.Monetary(compute="_compute_balance", currency_field="currency_id", store=True)
    move_id = fields.Many2one("account.move", string="قيد صرف السلفة", readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "جديد") == "جديد":
                vals["name"] = self.env["ir.sequence"].next_by_code("mhr.loan") or "سلفة"
        return super().create(vals_list)

    @api.depends("amount", "installment_ids.amount", "installment_ids.state")
    def _compute_balance(self):
        for rec in self:
            rec.balance = max(rec.amount - sum(rec.installment_ids.filtered(lambda x: x.state == "deducted").mapped("amount")), 0.0)

    def action_approve(self):
        for rec in self:
            if rec.amount <= 0 or rec.installment_count < 1:
                raise ValidationError(_("أدخل مبلغاً وعدداً صحيحاً للأقساط."))
            if rec.repayment_method == "fixed":
                rec.installment_ids.unlink()
                part = round(rec.amount / rec.installment_count, 2)
                remaining = rec.amount
                for i in range(rec.installment_count):
                    value = remaining if i == rec.installment_count - 1 else part
                    remaining -= value
                    due = fields.Date.add(rec.date, months=i + 1)
                    self.env["mhr.loan.installment"].create({"loan_id": rec.id, "due_date": due, "amount": value})
            else:
                if not rec.installment_ids or abs(sum(rec.installment_ids.mapped("amount")) - rec.amount) > 0.01:
                    raise ValidationError(_("في السلفة المرنة، أدخل الأقساط يدوياً ويجب أن يساوي مجموعها مبلغ السلفة."))
            rec.state = "approved"

    def action_disburse(self):
        for rec in self:
            company = rec.company_id
            if not company.mhr_loan_account_id or not company.mhr_payroll_journal_id:
                raise UserError(_("يرجى إعداد حساب السلف ودفتر اليومية من إعدادات الشركة."))
            journal = company.mhr_payroll_journal_id
            credit_account = journal.default_account_id
            if not credit_account:
                raise UserError(_("حدد الحساب الافتراضي لدفتر اليومية."))
            move = self.env["account.move"].create({"move_type": "entry", "date": rec.date, "journal_id": journal.id, "ref": rec.name, "line_ids": [(0, 0, {"name": rec.name, "account_id": company.mhr_loan_account_id.id, "debit": rec.amount, "credit": 0, "partner_id": rec.employee_id.work_contact_id.id or False}), (0, 0, {"name": rec.name, "account_id": credit_account.id, "debit": 0, "credit": rec.amount})]})
            move.action_post()
            rec.move_id = move.id
            rec.state = "disbursed"

    def action_close(self):
        for rec in self:
            if rec.balance > 0.00001:
                raise UserError(_("لا يمكن إغلاق السلفة قبل تسوية الرصيد المتبقي."))
            rec.state = "closed"

    def action_cancel(self):
        for rec in self:
            if rec.move_id and rec.move_id.state == "posted":
                raise UserError(_("لا يمكن إلغاء سلفة لها قيد مرحل؛ اعكس القيد أولاً."))
            rec.state = "cancel"

class MhrLoanInstallment(models.Model):
    _name = "mhr.loan.installment"
    _description = "Loan Installment"
    _order = "due_date, id"

    loan_id = fields.Many2one("mhr.loan", required=True, ondelete="cascade")
    employee_id = fields.Many2one(related="loan_id.employee_id", store=True)
    due_date = fields.Date(required=True)
    amount = fields.Monetary(required=True, currency_field="currency_id")
    currency_id = fields.Many2one(related="loan_id.currency_id")
    state = fields.Selection([("pending", "مستحق"), ("deducted", "مخصوم من الراتب")], default="pending", required=True)
    payslip_id = fields.Many2one("mhr.payslip", readonly=True)

class MhrAdjustment(models.Model):
    _name = "mhr.adjustment"
    _description = "Employee Penalty or Reward"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(required=True, string="البيان")
    employee_id = fields.Many2one("hr.employee", required=True, tracking=True)
    company_id = fields.Many2one(related="employee_id.company_id", store=True)
    currency_id = fields.Many2one(related="company_id.currency_id")
    date = fields.Date(default=fields.Date.context_today, required=True)
    kind = fields.Selection([("reward", "مكافأة"), ("penalty", "جزاء مالي"), ("absence", "غياب"), ("late", "تأخير")], required=True, tracking=True)
    amount = fields.Monetary(currency_field="currency_id", string="المبلغ")
    days = fields.Float(string="عدد الأيام/الساعات")
    deduction_amount = fields.Monetary(string="قيمة خصم الغياب/التأخير", currency_field="currency_id")
    notes = fields.Text(string="التفاصيل")
    state = fields.Selection([("draft", "مسودة"), ("approved", "معتمد"), ("applied", "محتسب في الراتب"), ("cancel", "ملغى")], default="draft", tracking=True)
    payslip_id = fields.Many2one("mhr.payslip", readonly=True)

    def action_approve(self):
        for rec in self:
            if rec.kind in ("reward", "penalty") and rec.amount <= 0:
                raise ValidationError(_("يجب إدخال مبلغ أكبر من صفر."))
            if rec.kind in ("absence", "late") and rec.days <= 0:
                raise ValidationError(_("أدخل عدد الأيام أو الساعات."))
            if rec.kind in ("absence", "late") and rec.deduction_amount < 0:
                raise ValidationError(_("قيمة الخصم لا يمكن أن تكون سالبة."))
            rec.state = "approved"

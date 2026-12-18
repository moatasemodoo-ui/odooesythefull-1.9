from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from dateutil.relativedelta import relativedelta


class FlousflowObligation(models.Model):
    _name = "flousflow.smart.obligation"
    _description = "FlousFlow Smart Obligation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "due_date asc, id desc"

    name = fields.Char(string="اسم الالتزام", required=True, tracking=True)
    company_id = fields.Many2one(
        "res.company", string="الشركة", required=True,
        default=lambda self: self.env.company, index=True
    )
    partner_id = fields.Many2one("res.partner", string="الشريك / الجهة", tracking=True)
    expense_account_id = fields.Many2one(
        "account.account", string="حساب المصروف",
        domain="[('account_type', 'in', ('expense', 'expense_direct_cost'))]",
        tracking=True
    )
    move_id = fields.Many2one(
        "account.move", string="قيد اليومية المرتبط",
        domain="[('state', '=', 'posted'), ('company_id', '=', company_id)]",
        tracking=True, ondelete="set null"
    )
    payable_line_id = fields.Many2one(
        "account.move.line", string="سطر الدائن/الالتزام للتسوية",
        domain="[('parent_state', '=', 'posted'), ('company_id', '=', company_id), ('reconciled', '=', False)]",
        help="اختر سطر حساب المورد/الدائن في القيد. تتم معرفة السداد من التسوية المحاسبية الفعلية لهذا السطر."
    )
    due_date = fields.Date(string="تاريخ الاستحقاق", required=True, tracking=True)
    start_date = fields.Date(string="بداية الفترة")
    end_date = fields.Date(string="نهاية الفترة")
    reminder_days = fields.Integer(string="التذكير قبل الاستحقاق (أيام)", default=10, required=True)
    reminder_date = fields.Date(string="تاريخ بدء التذكير", compute="_compute_reminder_date", store=True)
    recurrence = fields.Selection([
        ("none", "مرة واحدة"), ("monthly", "شهري"),
        ("quarterly", "ربع سنوي"), ("semiannual", "نصف سنوي"),
        ("yearly", "سنوي")
    ], string="التكرار", default="none", required=True)
    amount = fields.Monetary(string="قيمة الالتزام", currency_field="currency_id", tracking=True)
    paid_amount = fields.Monetary(string="المبلغ المسدد", currency_field="currency_id", compute="_compute_payment", store=False)
    remaining_amount = fields.Monetary(string="المتبقي", currency_field="currency_id", compute="_compute_payment", store=False)
    currency_id = fields.Many2one("res.currency", string="العملة", required=True,
                                  default=lambda self: self.env.company.currency_id)
    state = fields.Selection([
        ("draft", "مسودة"), ("upcoming", "قريب الاستحقاق"),
        ("due", "مستحق"), ("overdue", "متأخر"),
        ("partial", "مسدد جزئياً"), ("paid", "مسدد"),
        ("cancel", "ملغي")
    ], string="الحالة", compute="_compute_state", store=True, tracking=True)
    last_reminder_date = fields.Date(string="آخر تاريخ تنبيه", readonly=True)
    notes = fields.Text(string="ملاحظات")
    next_obligation_id = fields.Many2one("flousflow.smart.obligation", string="الاستحقاق التالي", readonly=True)

    @api.depends("due_date", "reminder_days")
    def _compute_reminder_date(self):
        for rec in self:
            rec.reminder_date = rec.due_date - relativedelta(days=rec.reminder_days) if rec.due_date else False

    def _get_reconciled_amount(self):
        self.ensure_one()
        line = self.payable_line_id
        if not line:
            return 0.0
        # Odoo's matched debit/credit amounts represent the amount settled against this line.
        return abs(line.amount_currency) - abs(line.amount_residual_currency) if line.currency_id else abs(line.balance) - abs(line.amount_residual)

    @api.depends("payable_line_id", "payable_line_id.amount_residual", "payable_line_id.amount_residual_currency",
                 "amount", "due_date", "reminder_date", "company_id")
    def _compute_payment(self):
        for rec in self:
            if rec.payable_line_id:
                line = rec.payable_line_id
                if line.currency_id and line.currency_id == rec.currency_id:
                    paid = max(0.0, abs(line.amount_currency) - abs(line.amount_residual_currency))
                    remaining = max(0.0, abs(line.amount_residual_currency))
                else:
                    paid = max(0.0, abs(line.balance) - abs(line.amount_residual))
                    remaining = abs(line.amount_residual)
                rec.paid_amount = min(paid, rec.amount) if rec.amount else paid
                rec.remaining_amount = min(remaining, rec.amount) if rec.amount else remaining
            else:
                rec.paid_amount = 0.0
                rec.remaining_amount = rec.amount

    @api.depends("due_date", "reminder_date", "payable_line_id", "payable_line_id.reconciled",
                 "payable_line_id.amount_residual", "payable_line_id.amount_residual_currency",
                 "amount", "company_id")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.state == "cancel":
                continue
            if rec.payable_line_id:
                line = rec.payable_line_id
                residual = abs(line.amount_residual_currency) if line.currency_id == rec.currency_id else abs(line.amount_residual)
                total = abs(line.amount_currency) if line.currency_id == rec.currency_id else abs(line.balance)
                if line.reconciled or (total and residual <= rec.currency_id.rounding):
                    rec.state = "paid"
                    continue
                if total and residual < total - rec.currency_id.rounding:
                    rec.state = "partial"
                    continue
            if rec.due_date and rec.due_date < today:
                rec.state = "overdue"
            elif rec.reminder_date and rec.reminder_date <= today:
                rec.state = "due"
            else:
                rec.state = "upcoming"

    @api.constrains("reminder_days", "amount", "start_date", "end_date")
    def _check_values(self):
        for rec in self:
            if rec.reminder_days < 0:
                raise ValidationError(_("عدد أيام التذكير لا يمكن أن يكون سالباً."))
            if rec.amount < 0:
                raise ValidationError(_("قيمة الالتزام لا يمكن أن تكون سالبة."))
            if rec.start_date and rec.end_date and rec.end_date < rec.start_date:
                raise ValidationError(_("نهاية الفترة يجب أن تكون بعد بدايتها."))

    @api.onchange("move_id")
    def _onchange_move_id(self):
        for rec in self:
            if rec.move_id:
                rec.partner_id = rec.move_id.partner_id
                expense_line = rec.move_id.line_ids.filtered(
                    lambda l: l.account_id.account_type in ("expense", "expense_direct_cost")
                )[:1]
                if expense_line:
                    rec.expense_account_id = expense_line.account_id
                    if not rec.amount:
                        rec.amount = abs(expense_line.balance)
                payable = rec.move_id.line_ids.filtered(
                    lambda l: l.account_id.account_type in ("liability_payable", "liability_current")
                    and not l.reconciled
                )[:1]
                if payable:
                    rec.payable_line_id = payable

    def action_mark_cancel(self):
        self.write({"state": "cancel"})
        return True

    def action_reset_draft(self):
        self.write({"state": "draft"})
        return True

    def action_create_next(self):
        for rec in self:
            if rec.recurrence == "none":
                raise UserError(_("هذا الالتزام غير متكرر."))
            if rec.next_obligation_id:
                raise UserError(_("تم إنشاء الاستحقاق التالي مسبقاً."))
            delta = {
                "monthly": relativedelta(months=1),
                "quarterly": relativedelta(months=3),
                "semiannual": relativedelta(months=6),
                "yearly": relativedelta(years=1),
            }[rec.recurrence]
            vals = {
                "name": rec.name,
                "company_id": rec.company_id.id,
                "partner_id": rec.partner_id.id,
                "expense_account_id": rec.expense_account_id.id,
                "due_date": rec.due_date + delta,
                "start_date": rec.start_date + delta if rec.start_date else False,
                "end_date": rec.end_date + delta if rec.end_date else False,
                "reminder_days": rec.reminder_days,
                "recurrence": rec.recurrence,
                "amount": rec.amount,
                "currency_id": rec.currency_id.id,
                "notes": rec.notes,
            }
            new_rec = self.create(vals)
            rec.next_obligation_id = new_rec
        return True

    @api.model
    def _cron_send_due_reminders(self):
        today = fields.Date.today()
        records = self.search([
            ("state", "not in", ("paid", "cancel")),
            ("reminder_date", "<=", today),
            "|", ("last_reminder_date", "=", False), ("last_reminder_date", "<", today),
        ])
        for rec in records:
            # Refresh computed status before notifying.
            rec.invalidate_recordset(["state"])
            if rec.state in ("paid", "cancel"):
                continue
            rec.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=_("تذكير باستحقاق: %s") % rec.name,
                note=_("الالتزام %s للشريك %s يستحق بتاريخ %s. الحالة الحالية: %s") %
                     (rec.name, rec.partner_id.display_name or "-", rec.due_date, dict(rec._fields["state"].selection).get(rec.state)),
                date_deadline=rec.due_date,
            )
            rec.message_post(body=_("تم إنشاء تذكير بالاستحقاق بتاريخ %s.") % rec.due_date)
            rec.last_reminder_date = today

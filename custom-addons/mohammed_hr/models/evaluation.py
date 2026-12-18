# -*- coding: utf-8 -*-
# Employee evaluations for Mohammed HR (Odoo.Esy).
#
# There is NO evaluation model in Odoo 19 Community: appraisals
# (hr_appraisal / hr.appraisal) are Enterprise-only, and the old
# hr.evaluation model no longer exists. This is therefore a new,
# deliberately minimal model: one evaluation per employee per period,
# with weighted criteria lines (goal / target / score 0-5), a computed
# weighted total and a grade label. No 360 feedback, no survey, no
# appraisal plans — those stay out of scope until the product needs them.
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class MhrEvaluation(models.Model):
    _name = "mohammed.hr.evaluation"
    _description = "Employee Evaluation"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_from desc, id desc"

    name = fields.Char(string="التقييم", required=True, copy=False, default="جديد", tracking=True)
    employee_id = fields.Many2one("hr.employee", string="الموظف", required=True, tracking=True)
    evaluator_id = fields.Many2one(
        "hr.employee",
        string="المقيّم",
        default=lambda self: self._default_evaluator_id(),
        tracking=True,
        help="مدير الموظف المباشر افتراضياً، ويمكن تغييره.",
    )
    company_id = fields.Many2one(
        "res.company", string="الشركة", related="employee_id.company_id", store=True, readonly=True
    )
    date_from = fields.Date(
        string="من تاريخ",
        required=True,
        default=lambda self: fields.Date.start_of(fields.Date.today(), "month"),
    )
    date_to = fields.Date(
        string="إلى تاريخ",
        required=True,
        default=lambda self: fields.Date.end_of(fields.Date.today(), "month"),
    )
    state = fields.Selection(
        string="الحالة",
        selection=[
            ("draft", "مسودة"),
            ("submitted", "مرسل للتقييم"),
            ("validated", "معتمد"),
            ("cancel", "ملغى"),
        ],
        default="draft",
        tracking=True,
    )
    line_ids = fields.One2many(
        "mohammed.hr.evaluation.line", "evaluation_id", string="بنود التقييم"
    )
    total_score = fields.Float(
        string="الدرجة الإجمالية (0-5)",
        compute="_compute_total_score",
        store=True,
        help="المتوسط المرجح لدرجات البنود حسب أوزانها. صفر عند غياب البنود أو غياب الأوزان.",
    )
    grade = fields.Char(
        string="التقدير",
        compute="_compute_total_score",
        store=True,
    )
    strengths = fields.Text(string="نقاط القوة")
    improvements = fields.Text(string="نقاط التحسين")
    notes = fields.Text(string="ملاحظات")

    @api.model
    def _default_evaluator_id(self):
        employee_id = self.env.context.get("default_employee_id")
        if employee_id:
            employee = self.env["hr.employee"].browse(employee_id)
            return employee.parent_id.id
        return False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "جديد") == "جديد":
                vals["name"] = (
                    self.env["ir.sequence"].next_by_code("mhr.evaluation")
                    or "تقييم"
                )
        return super().create(vals_list)

    @api.depends("line_ids.score", "line_ids.weight")
    def _compute_total_score(self):
        for rec in self:
            total_weight = sum(rec.line_ids.mapped("weight"))
            if total_weight > 0:
                total = (
                    sum(line.score * line.weight for line in rec.line_ids)
                    / total_weight
                )
            else:
                total = 0.0
            rec.total_score = round(total, 2)
            if not rec.line_ids:
                rec.grade = ""
            elif total >= 4.5:
                rec.grade = "ممتاز"
            elif total >= 3.5:
                rec.grade = "جيد جداً"
            elif total >= 2.5:
                rec.grade = "جيد"
            elif total >= 1.5:
                rec.grade = "مقبول"
            else:
                rec.grade = "ضعيف"

    @api.constrains("date_from", "date_to")
    def _check_dates(self):
        for rec in self:
            if rec.date_to < rec.date_from:
                raise ValidationError(_("تاريخ النهاية يجب أن يكون بعد تاريخ البداية."))

    def action_submit(self):
        for rec in self:
            if rec.state != "draft":
                continue
            if not rec.line_ids:
                raise UserError(_("أضف بنود التقييم قبل الإرسال."))
            if not rec.evaluator_id:
                raise UserError(_("حدد المقيّم قبل الإرسال."))
            rec.state = "submitted"

    def action_validate(self):
        for rec in self:
            if rec.state != "submitted":
                continue
            rec.state = "validated"

    def action_cancel(self):
        for rec in self:
            if rec.state == "validated":
                raise UserError(_("لا يمكن إلغاء تقييم معتمد؛ أعد فتحه كمسودة أولاً إن لزم."))
            rec.state = "cancel"

    def action_reset_draft(self):
        for rec in self:
            if rec.state not in ("cancel", "submitted"):
                continue
            rec.state = "draft"


class MhrEvaluationLine(models.Model):
    _name = "mohammed.hr.evaluation.line"
    _description = "Employee Evaluation Line"
    _order = "id"

    evaluation_id = fields.Many2one(
        "mohammed.hr.evaluation", string="التقييم", required=True, ondelete="cascade"
    )
    name = fields.Char(string="الهدف / المعيار", required=True)
    target = fields.Char(string="الهدف المطلوب")
    weight = fields.Float(string="الوزن (%)", default=10.0)
    score = fields.Float(string="الدرجة (0-5)", default=0.0)
    comment = fields.Text(string="تعليق")

    @api.constrains("weight", "score")
    def _check_line_values(self):
        for line in self:
            if line.score < 0 or line.score > 5:
                raise ValidationError(_("الدرجة يجب أن تكون بين 0 و 5."))
            if line.weight < 0 or line.weight > 100:
                raise ValidationError(_("الوزن يجب أن يكون بين 0 و 100."))
            total_weight = sum(line.evaluation_id.line_ids.mapped("weight"))
            if total_weight > 100:
                raise ValidationError(
                    _("مجموع أوزان بنود التقييم لا يجوز أن يتجاوز 100.")
                )

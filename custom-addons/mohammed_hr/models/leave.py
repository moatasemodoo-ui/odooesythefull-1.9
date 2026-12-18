# -*- coding: utf-8 -*-
# Leave extension for Mohammed HR (Odoo.Esy).
#
# Odoo 19 Community already provides the whole Time Off workflow
# (module hr_holidays): hr.leave.type (types, allocation requirement,
# approval chain), hr.leave (requests with draft / confirm / validate1 /
# validate / refuse states) and hr.leave.allocation (balances). Nothing
# of that is rebuilt here: this file only adds the company link, the
# payroll-deduction flag on the type (used later by payroll, never
# computed here) and a remaining-balance display on the request.
from odoo import api, fields, models


class HrLeaveType(models.Model):
    _inherit = "hr.leave.type"

    mhr_deduct_from_salary = fields.Boolean(
        string="تخصم من الراتب",
        default=False,
        help="عند تفعيلها تعتبر أيام هذا النوع من الإجازات غير مدفوعة الأجر، ويُرجع إليها عند احتساب الرواتب.",
    )
    mhr_payroll_code = fields.Char(
        string="رمز الرواتب",
        help="رمز مختصر لهذا النوع يستخدم عند ربط الإجازات بكشوف الرواتب، مثال: ANNUAL.",
    )


class HrLeave(models.Model):
    _inherit = "hr.leave"

    mhr_company_id = fields.Many2one(
        "res.company",
        string="الشركة",
        related="employee_id.company_id",
        store=True,
        readonly=True,
    )
    mhr_deduct_from_salary = fields.Boolean(
        string="تخصم من الراتب",
        related="holiday_status_id.mhr_deduct_from_salary",
        readonly=True,
    )
    mhr_remaining_days = fields.Float(
        string="الرصيد المتبقي (أيام)",
        compute="_compute_mhr_remaining_days",
        help="أيام الرصيد المعتمد لهذا الموظف في هذا النوع مطروحاً منها الإجازات المعتمدة. في طلب مسودة يظهر الرصيد المتاح قبل هذا الطلب، وفي طلب معتمد يظهر الرصيد بعد خصم هذا الطلب.",
    )

    # "state" must be a dependency: the value drops when THIS leave is
    # validated, and without it the ORM cache keeps serving the
    # pre-validation figure for the rest of the transaction.
    @api.depends("employee_id", "holiday_status_id", "state")
    def _compute_mhr_remaining_days(self):
        for leave in self:
            remaining = 0.0
            if leave.employee_id and leave.holiday_status_id:
                allocations = self.env["hr.leave.allocation"].search(
                    [
                        ("employee_id", "=", leave.employee_id.id),
                        ("holiday_status_id", "=", leave.holiday_status_id.id),
                        ("state", "=", "validate"),
                    ]
                )
                taken = self.env["hr.leave"].search(
                    [
                        ("employee_id", "=", leave.employee_id.id),
                        ("holiday_status_id", "=", leave.holiday_status_id.id),
                        ("state", "=", "validate"),
                    ]
                )
                remaining = sum(allocations.mapped("number_of_days")) - sum(
                    taken.mapped("number_of_days")
                )
            leave.mhr_remaining_days = remaining

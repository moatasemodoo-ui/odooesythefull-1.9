# -*- coding: utf-8 -*-
# Attendance extension for Mohammed HR (Odoo.Esy).
#
# Odoo 19 Community already provides hr.attendance (module hr_attendance)
# with check_in / check_out, worked_hours, the employee working schedule
# (resource_calendar_id, related to the employee) and a draft / validated /
# refused workflow. Nothing of that is rebuilt here: this file only adds
# the company link, the calendar comparison (expected hours / late minutes),
# a correction note and two integrity guards.
import pytz

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class HrAttendance(models.Model):
    _inherit = "hr.attendance"

    mhr_company_id = fields.Many2one(
        "res.company",
        string="الشركة",
        related="employee_id.company_id",
        store=True,
        readonly=True,
    )
    mhr_expected_hours = fields.Float(
        string="الساعات المتوقعة حسب التقويم",
        compute="_compute_mhr_calendar_values",
        store=True,
        help="مجموع ساعات العمل في تقويم الموظف ليوم الدخول. صفر في أيام العطل الأسبوعية أو عند غياب التقويم.",
    )
    mhr_late_minutes = fields.Integer(
        string="دقائق التأخير",
        compute="_compute_mhr_calendar_values",
        store=True,
        help="الفرق بين وقت الدخول الفعلي وأول وقت عمل في تقويم الموظف لذلك اليوم، بالدقائق. صفر عند الحضور في الوقت أو قبله.",
    )
    mhr_note = fields.Text(string="ملاحظة")

    @api.depends(
        "check_in",
        "employee_id.resource_calendar_id",
        "employee_id.resource_calendar_id.attendance_ids",
    )
    def _compute_mhr_calendar_values(self):
        for att in self:
            expected = 0.0
            late = 0
            calendar = att.employee_id.resource_calendar_id
            if att.check_in and calendar:
                # Odoo stores datetimes naive in UTC; resource.calendar
                # attendance lines use dayofweek '0' (Monday) .. '6'.
                weekday = str(att.check_in.weekday())
                lines = calendar.attendance_ids.filtered(
                    lambda a: a.dayofweek == weekday
                )
                expected = sum(line.hour_to - line.hour_from for line in lines)
                if lines:
                    start_minutes = int(min(line.hour_from for line in lines) * 60)
                    try:
                        tz = pytz.timezone(calendar.tz or "UTC")
                    except Exception:
                        tz = pytz.utc
                    check_in = att.check_in
                    if check_in.tzinfo is None:
                        check_in = pytz.utc.localize(check_in)
                    local_in = check_in.astimezone(tz)
                    arrived = local_in.hour * 60 + local_in.minute
                    late = max(0, arrived - start_minutes)
            att.mhr_expected_hours = expected
            att.mhr_late_minutes = late

    @api.constrains("check_in", "check_out")
    def _check_mhr_check_out_after_check_in(self):
        for att in self:
            # Match core hr_attendance semantics (check_out < check_in is
            # invalid; equality is allowed): Odoo datetimes carry second
            # precision, so a check-in and check-out written by the
            # module's own toggle inside the same second are equal, and a
            # strict "<=" guard made the toggle raise on its own records.
            if att.check_out and att.check_out < att.check_in:
                raise ValidationError(_("وقت الخروج لا يمكن أن يكون قبل وقت الدخول."))

    @api.constrains("employee_id", "check_out")
    def _check_mhr_single_open_attendance(self):
        for att in self:
            if not att.check_out:
                open_count = self.search_count(
                    [
                        ("employee_id", "=", att.employee_id.id),
                        ("check_out", "=", False),
                        ("id", "!=", att.id),
                    ]
                )
                if open_count:
                    raise ValidationError(
                        _("يوجد تسجيل دخول مفتوح لهذا الموظف؛ سجّل الخروج أولاً.")
                    )

    def action_mhr_check_out_now(self):
        """Close an open attendance with the current time."""
        for att in self:
            if att.check_out:
                raise UserError(_("تم تسجيل الخروج لهذا السجل مسبقاً."))
            att.check_out = fields.Datetime.now()

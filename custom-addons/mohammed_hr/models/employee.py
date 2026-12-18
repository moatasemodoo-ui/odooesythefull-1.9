from odoo import fields, models


class HrEmployee(models.Model):
    _inherit = "hr.employee"

    mhr_monthly_wage = fields.Monetary(string="الراتب الشهري", currency_field="mhr_currency_id", tracking=True)
    mhr_monthly_allowance = fields.Monetary(string="البدلات الشهرية", currency_field="mhr_currency_id", tracking=True)
    mhr_currency_id = fields.Many2one(related="company_id.currency_id", readonly=True)
    mhr_loan_ids = fields.One2many("mhr.loan", "employee_id", string="السلف")
    mhr_payslip_ids = fields.One2many("mhr.payslip", "employee_id", string="كشوف الرواتب")
    # Evaluations are a new Mohammed HR model (no Community equivalent).
    # attendance_ids IS a native One2many added by hr_attendance, so it is
    # NOT redefined here. leave_ids does NOT exist on hr.employee in Odoo 19
    # (verified against Odoo 19.0 hr/models/hr_employee.py), so leaves get
    # their own One2many below instead of assuming the native field.
    mhr_leave_ids = fields.One2many("hr.leave", "employee_id", string="الإجازات")
    mhr_evaluation_ids = fields.One2many(
        "mohammed.hr.evaluation", "employee_id", string="التقييمات"
    )

    def action_mhr_toggle_attendance(self):
        """Check the employee out if an open attendance exists, else check in.

        Uses only the native hr.attendance fields (employee_id, check_in,
        check_out); the native kiosk / systray check-in/out stays untouched.
        """
        self.ensure_one()
        attendance = self.env["hr.attendance"]
        open_attendance = attendance.search(
            [("employee_id", "=", self.id), ("check_out", "=", False)], limit=1
        )
        if open_attendance:
            open_attendance.action_mhr_check_out_now()
        else:
            attendance.create(
                {"employee_id": self.id, "check_in": fields.Datetime.now()}
            )

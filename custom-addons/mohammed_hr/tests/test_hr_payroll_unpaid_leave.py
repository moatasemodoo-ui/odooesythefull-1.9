# -*- coding: utf-8 -*-
# Payroll: unpaid-leave deduction (wage / 30 x days) and attendance
# summary on the payslip. Written for the pre-19 hr_holidays API;
# Phase 2 of the Ready rebuild ported the fixtures to Odoo 19
# (Boolean requires_allocation/employee_requests, action_approve
# approval flow, explicit working-calendar control) and the suite
# now executes green — see BUILD-LOG.md, Phase 2.
from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "mohammed_hr")
class TestHrPayrollUnpaidLeaveAttendance(TransactionCase):
    # December 2026: 1st is a Tuesday; 7th is a Monday.
    # Fixed dates keep the tests independent of the run date.

    def _calendar(self):
        return self.env["resource.calendar"].create(
            {
                "name": "Test Calendar",
                "tz": "UTC",
                "attendance_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Day %s" % day,
                            "dayofweek": str(day),
                            "hour_from": 9,
                            "hour_to": 17,
                        },
                    )
                    for day in range(5)  # Monday (0) .. Friday (4)
                ],
            }
        )

    def _employee(self, name, wage=3000.0, calendar=None):
        employee = self.env["hr.employee"].create({"name": name})
        employee.mhr_monthly_wage = wage
        employee.mhr_monthly_allowance = 0.0
        # A new employee silently inherits the company working calendar
        # in Odoo 19; the tests that pass no calendar are written for a
        # genuinely calendar-less employee, so clear it explicitly
        # instead of relying on the create default.
        employee.resource_calendar_id = calendar or False
        return employee

    def _leave_type(self, name, deduct):
        return self.env["hr.leave.type"].create(
            {
                "name": name,
                # Odoo 19: both fields are Booleans. The pre-19 Selection
                # strings used here before ("no") are truthy and silently
                # turned allocation ON, which made every leave raise
                # "You do not have any allocation for this time off type".
                "requires_allocation": False,
                "employee_requests": True,
                "leave_validation_type": "no_validation",
                "allocation_validation_type": "hr",
                "request_unit": "day",
                "mhr_deduct_from_salary": deduct,
            }
        )

    def _validated_leave(self, employee, leave_type, date_from, date_to):
        leave = self.env["hr.leave"].create(
            {
                "employee_id": employee.id,
                "holiday_status_id": leave_type.id,
                "request_date_from": date_from,
                "request_date_to": date_to,
            }
        )
        # Odoo 19 removed hr.leave.action_confirm/action_validate; the
        # single public entry point is action_approve(), which also
        # performs the validation step when the approver may validate.
        leave.action_approve()
        if leave.state != "validate":
            leave.action_approve()
        self.assertEqual(leave.state, "validate")
        return leave

    def _payslip(self, employee, apply_deduction=None):
        vals = {
            "employee_id": employee.id,
            "date_from": "2026-12-01",
            "date_to": "2026-12-31",
        }
        if apply_deduction is not None:
            vals["mhr_apply_unpaid_leave_deduction"] = apply_deduction
        return self.env["mhr.payslip"].create(vals)

    def test_unpaid_leave_deduction(self):
        employee = self._employee("Unpaid Leave Employee")
        leave_type = self._leave_type("Test Unpaid", True)
        leave = self._validated_leave(
            employee, leave_type, "2026-12-07", "2026-12-09"
        )
        self.assertAlmostEqual(leave.number_of_days, 3.0, places=2)
        slip = self._payslip(employee)
        self.assertAlmostEqual(slip.wage, 3000.0, places=2)
        self.assertAlmostEqual(slip.unpaid_leave_days, 3.0, places=2)
        # 3000 / 30 x 3 = 300.
        self.assertAlmostEqual(slip.unpaid_leave_amount, 300.0, places=2)
        self.assertIn(leave, slip.unpaid_leave_ids)
        self.assertAlmostEqual(slip.net_amount, 2700.0, places=2)

    def test_unpaid_leave_deduction_applied_by_default(self):
        # The payslip toggle defaults to True, so the deduction applies
        # exactly as before (3000 / 30 x 3 = 300) when the payslip is
        # created without passing the flag explicitly.
        employee = self._employee("Default Deduction Employee")
        leave_type = self._leave_type("Test Unpaid", True)
        leave = self._validated_leave(
            employee, leave_type, "2026-12-07", "2026-12-09"
        )
        slip = self._payslip(employee)
        self.assertTrue(slip.mhr_apply_unpaid_leave_deduction)
        self.assertAlmostEqual(slip.unpaid_leave_days, 3.0, places=2)
        # 3000 / 30 x 3 = 300.
        self.assertAlmostEqual(slip.unpaid_leave_amount, 300.0, places=2)
        self.assertIn(leave, slip.unpaid_leave_ids)
        self.assertAlmostEqual(slip.net_amount, 2700.0, places=2)

    def test_unpaid_leave_deduction_disabled_by_choice(self):
        # Payslip toggle off + leave-type flag on: no deduction at all.
        employee = self._employee("Disabled Deduction Employee")
        leave_type = self._leave_type("Test Unpaid", True)
        self._validated_leave(employee, leave_type, "2026-12-07", "2026-12-09")
        slip = self._payslip(employee, apply_deduction=False)
        self.assertFalse(slip.mhr_apply_unpaid_leave_deduction)
        self.assertAlmostEqual(slip.unpaid_leave_days, 0.0, places=2)
        self.assertAlmostEqual(slip.unpaid_leave_amount, 0.0, places=2)
        self.assertFalse(slip.unpaid_leave_ids)
        self.assertAlmostEqual(slip.net_amount, 3000.0, places=2)

    def test_unpaid_leave_deduction_toggle_off_after_create(self):
        # Switching the toggle off on an existing draft payslip
        # recomputes the deduction to zero (stored computed fields
        # depend on the toggle).
        employee = self._employee("Toggle Off Employee")
        leave_type = self._leave_type("Test Unpaid", True)
        self._validated_leave(employee, leave_type, "2026-12-07", "2026-12-09")
        slip = self._payslip(employee)
        self.assertAlmostEqual(slip.unpaid_leave_amount, 300.0, places=2)
        slip.mhr_apply_unpaid_leave_deduction = False
        self.assertAlmostEqual(slip.unpaid_leave_days, 0.0, places=2)
        self.assertAlmostEqual(slip.unpaid_leave_amount, 0.0, places=2)
        self.assertFalse(slip.unpaid_leave_ids)
        self.assertAlmostEqual(slip.net_amount, 3000.0, places=2)

    def test_paid_leave_not_deducted(self):
        employee = self._employee("Paid Leave Employee")
        leave_type = self._leave_type("Test Annual", False)
        self._validated_leave(employee, leave_type, "2026-12-07", "2026-12-08")
        slip = self._payslip(employee)
        self.assertAlmostEqual(slip.unpaid_leave_days, 0.0, places=2)
        self.assertAlmostEqual(slip.unpaid_leave_amount, 0.0, places=2)
        self.assertFalse(slip.unpaid_leave_ids)
        self.assertAlmostEqual(slip.net_amount, 3000.0, places=2)

    def test_unpaid_leave_partial_overlap_prorated(self):
        # Leave 2026-12-30 .. 2027-01-02 (4 days); only Dec 30-31 fall
        # inside the December payslip, so 2 of 4 days are deducted.
        # No working calendar on this employee, so number_of_days is
        # the plain calendar-day count (4.0).
        employee = self._employee("Straddling Leave Employee")
        leave_type = self._leave_type("Test Unpaid", True)
        self._validated_leave(employee, leave_type, "2026-12-30", "2027-01-02")
        slip = self._payslip(employee)
        self.assertAlmostEqual(slip.unpaid_leave_days, 2.0, places=2)
        self.assertAlmostEqual(slip.unpaid_leave_amount, 200.0, places=2)
        self.assertAlmostEqual(slip.net_amount, 2800.0, places=2)

    def test_attendance_summary_on_payslip(self):
        # December 2026 has 23 Mon-Fri working days. Two check-ins:
        # Mon 2026-12-07 09:30 (30 min late) and Tue 2026-12-08 09:00.
        calendar = self._calendar()
        employee = self._employee(
            "Attendance Payslip Employee", calendar=calendar
        )
        self.env["hr.attendance"].create(
            {
                "employee_id": employee.id,
                "check_in": fields.Datetime.to_datetime("2026-12-07 09:30:00"),
                "check_out": fields.Datetime.to_datetime("2026-12-07 17:00:00"),
            }
        )
        self.env["hr.attendance"].create(
            {
                "employee_id": employee.id,
                "check_in": fields.Datetime.to_datetime("2026-12-08 09:00:00"),
                "check_out": fields.Datetime.to_datetime("2026-12-08 17:00:00"),
            }
        )
        slip = self._payslip(employee)
        self.assertAlmostEqual(slip.attendance_present_days, 2.0, places=2)
        self.assertAlmostEqual(slip.attendance_absence_days, 21.0, places=2)
        self.assertEqual(slip.attendance_late_days, 1)
        self.assertEqual(slip.attendance_late_minutes, 30)
        # Attendance fields are display-only: no automatic money deduction.
        self.assertAlmostEqual(slip.unpaid_leave_amount, 0.0, places=2)
        self.assertAlmostEqual(slip.net_amount, 3000.0, places=2)

    def test_attendance_without_calendar_no_absence(self):
        # Without a working calendar the expected working days cannot be
        # determined, so absence stays 0 instead of inventing a number.
        employee = self._employee("No Calendar Employee")
        self.env["hr.attendance"].create(
            {
                "employee_id": employee.id,
                "check_in": fields.Datetime.to_datetime("2026-12-07 09:00:00"),
                "check_out": fields.Datetime.to_datetime("2026-12-07 17:00:00"),
            }
        )
        slip = self._payslip(employee)
        self.assertAlmostEqual(slip.attendance_present_days, 1.0, places=2)
        self.assertAlmostEqual(slip.attendance_absence_days, 0.0, places=2)
        self.assertEqual(slip.attendance_late_days, 0)
        self.assertEqual(slip.attendance_late_minutes, 0)

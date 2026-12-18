# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "mohammed_hr")
class TestHrAttendanceLeaveEvaluation(TransactionCase):
    # Monday 2026-11-23, Tuesday 2026-12-01. Fixed dates keep the tests
    # independent of the time the suite runs.
    MON_0930 = fields.Datetime.to_datetime("2026-11-23 09:30:00")
    MON_1700 = fields.Datetime.to_datetime("2026-11-23 17:00:00")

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

    def _employee(self, name, calendar=None, parent=None):
        employee = self.env["hr.employee"].create({"name": name})
        if calendar:
            employee.resource_calendar_id = calendar
        if parent:
            employee.parent_id = parent
        return employee

    def test_attendance_calendar_values(self):
        calendar = self._calendar()
        employee = self._employee("Attendance Employee", calendar=calendar)
        attendance = self.env["hr.attendance"].create(
            {
                "employee_id": employee.id,
                "check_in": self.MON_0930,
                "check_out": self.MON_1700,
            }
        )
        self.assertAlmostEqual(attendance.mhr_expected_hours, 8.0, places=2)
        self.assertEqual(attendance.mhr_late_minutes, 30)
        self.assertAlmostEqual(attendance.worked_hours, 7.5, places=2)

    def test_attendance_single_open(self):
        calendar = self._calendar()
        employee = self._employee("Open Attendance Employee", calendar=calendar)
        self.env["hr.attendance"].create(
            {"employee_id": employee.id, "check_in": self.MON_0930}
        )
        with self.assertRaises(ValidationError):
            self.env["hr.attendance"].create(
                {
                    "employee_id": employee.id,
                    "check_in": fields.Datetime.to_datetime(
                        "2026-11-24 09:00:00"
                    ),
                }
            )

    def test_attendance_toggle(self):
        employee = self._employee("Toggle Employee")
        employee.action_mhr_toggle_attendance()
        open_attendance = self.env["hr.attendance"].search(
            [("employee_id", "=", employee.id), ("check_out", "=", False)]
        )
        self.assertEqual(len(open_attendance), 1)
        employee.action_mhr_toggle_attendance()
        self.assertFalse(open_attendance.check_out is False)

    def test_leave_remaining_balance(self):
        employee = self._employee("Leave Employee")
        leave_type = self.env["hr.leave.type"].create(
            {
                "name": "Test Annual",
                # Odoo 19: Boolean fields (the pre-19 "yes"/"no"
                # Selection strings are truthy and unreliable here).
                "requires_allocation": True,
                "employee_requests": True,
                # A two-step type on purpose: with "no_validation",
                # Odoo 19 validates a request immediately at creation,
                # so the draft state this test exercises (remaining
                # balance BEFORE the request is deducted) never exists.
                "leave_validation_type": "both",
                "allocation_validation_type": "hr",
                "request_unit": "day",
            }
        )
        allocation = self.env["hr.leave.allocation"].create(
            {
                "name": "Test allocation",
                "employee_id": employee.id,
                "holiday_status_id": leave_type.id,
                "number_of_days": 10,
            }
        )
        # Odoo 19 removed action_confirm/action_validate on allocations
        # and leaves; action_approve() is the single public entry point
        # and performs validation when the approver may validate.
        allocation.action_approve()
        if allocation.state != "validate":
            allocation.action_approve()
        self.assertEqual(allocation.state, "validate")

        leave = self.env["hr.leave"].create(
            {
                "employee_id": employee.id,
                "holiday_status_id": leave_type.id,
                "request_date_from": "2026-12-01",
                "request_date_to": "2026-12-02",
            }
        )
        self.assertAlmostEqual(leave.mhr_remaining_days, 10.0, places=2)
        leave.action_approve()
        if leave.state != "validate":
            leave.action_approve()
        self.assertEqual(leave.state, "validate")
        self.assertAlmostEqual(leave.mhr_remaining_days, 8.0, places=2)

    def test_evaluation_weighted_total(self):
        manager = self._employee("Evaluation Manager")
        employee = self._employee("Evaluation Employee", parent=manager)
        evaluation = self.env["mohammed.hr.evaluation"].create(
            {
                "employee_id": employee.id,
                "evaluator_id": manager.id,
                "date_from": "2026-11-01",
                "date_to": "2026-11-30",
                "line_ids": [
                    (0, 0, {"name": "جودة العمل", "weight": 60, "score": 4}),
                    (0, 0, {"name": "الالتزام", "weight": 40, "score": 5}),
                ],
            }
        )
        self.assertAlmostEqual(evaluation.total_score, 4.4, places=2)
        self.assertEqual(evaluation.grade, "جيد جداً")
        evaluation.action_submit()
        self.assertEqual(evaluation.state, "submitted")
        evaluation.action_validate()
        self.assertEqual(evaluation.state, "validated")

    def test_evaluation_weight_limit(self):
        manager = self._employee("Weight Manager")
        employee = self._employee("Weight Employee", parent=manager)
        evaluation = self.env["mohammed.hr.evaluation"].create(
            {
                "employee_id": employee.id,
                "evaluator_id": manager.id,
                "date_from": "2026-11-01",
                "date_to": "2026-11-30",
                "line_ids": [
                    (0, 0, {"name": "معيار أول", "weight": 60, "score": 4}),
                ],
            }
        )
        with self.assertRaises(ValidationError):
            self.env["mohammed.hr.evaluation.line"].create(
                {
                    "evaluation_id": evaluation.id,
                    "name": "معيار ثان",
                    "weight": 60,
                    "score": 3,
                }
            )

    def test_evaluation_date_constraint(self):
        employee = self._employee("Date Employee")
        with self.assertRaises(ValidationError):
            self.env["mohammed.hr.evaluation"].create(
                {
                    "employee_id": employee.id,
                    "date_from": "2026-11-30",
                    "date_to": "2026-11-01",
                }
            )

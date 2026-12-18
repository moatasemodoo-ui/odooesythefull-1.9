# Mohammed HR for Odoo 19 Community - v0.3.0

## Added in v0.3
- Attendance on the native Odoo 19 Community `hr.attendance` model
  (`hr_attendance` dependency, inherited only): company link, expected
  hours and late minutes computed from the employee working schedule
  (`resource.calendar`), one open check-in per employee, check-out guard,
  and a check-in/out button on the employee form. Native check-in/out,
  worked hours, kiosk and validation workflow are NOT rebuilt.
- Time off on the native Odoo 19 Community `hr.leave` / `hr.leave.type` /
  `hr.leave.allocation` models (`hr_holidays` dependency, inherited only):
  three default leave types (annual, sick, unpaid), approval workflow
  and balances stay native; added a payroll-deduction flag and payroll
  code on the type, and a remaining-balance display on the request.
- Employee evaluations as a new minimal model `mohammed.hr.evaluation`
  with weighted criteria lines (score 0-5), computed weighted total and
  grade, draft / submitted / validated / cancelled workflow. There is no
  evaluation model in Odoo 19 Community (`hr_appraisal` is Enterprise),
  so nothing native was replaced here.
- Arabic/English translations (`i18n/ar.po`, `i18n/en.po`) and tests
  (`tests/test_hr_attendance_leave_evaluation.py`, 7 tests, run only
  inside Odoo — not verified by static checks).

## Added in v0.2
- Enterprise-inspired backend dashboard with employee, payroll, loan and adjustment indicators.
- Employee menu.
- Reports menu with pivot/graph analysis for payroll, loans and adjustments, plus paid payslips list.
- Company accounting setup entry under Settings (system administrators only).
- Arabic RTL dashboard layout.

## Installation
Copy `mohammed_hr` into a directory in `addons_path`, restart Odoo, update Apps list, then install/upgrade Mohammed HR.

## Notes
- Dashboard figures summarize currently accessible records; payroll totals are across all payslips in the database, not a date-filtered monthly total yet.
- Accounting configuration is maintained on the company form in the Mohammed HR tab.
- Validate journal/account mapping and test on a disposable database before posting real accounting entries.
- This module is a functional foundation, not a substitute for local payroll/legal compliance review.

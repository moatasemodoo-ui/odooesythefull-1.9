from odoo import fields
from odoo.tests import tagged

from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestWorkingHoursRouting(WhatsAppCommon):
    # Monday 2026-11-23 10:00 UTC and 20:00 UTC, Sunday 2026-11-22
    # 10:00 UTC. Fixed datetimes keep the tests independent of the
    # time the suite runs; calendars below use tz "UTC".
    MON_10 = fields.Datetime.to_datetime("2026-11-23 10:00:00")
    MON_20 = fields.Datetime.to_datetime("2026-11-23 20:00:00")
    SUN_10 = fields.Datetime.to_datetime("2026-11-22 10:00:00")

    def _calendar(self, attendances, tz="UTC"):
        return self.env["resource.calendar"].create(
            {
                "name": "WhatsApp Test Calendar",
                "tz": tz,
                "attendance_ids": [
                    (
                        0,
                        0,
                        {
                            "name": "Attendance %s" % day,
                            "dayofweek": day,
                            "hour_from": hour_from,
                            "hour_to": hour_to,
                        },
                    )
                    for day, hour_from, hour_to in attendances
                ],
            }
        )

    def test_no_calendar_means_always_working(self):
        self.assertTrue(self.team.is_working_now(self.MON_20))
        self.assertTrue(self.team.is_working_now(self.SUN_10))
        self.assertTrue(self.number.is_working_now(self.MON_20))

    def test_calendar_attendance_hours(self):
        self.team.work_calendar_id = self._calendar([("0", 9, 17)])
        self.assertTrue(self.team.is_working_now(self.MON_10))
        self.assertFalse(self.team.is_working_now(self.MON_20))
        self.assertFalse(self.team.is_working_now(self.SUN_10))

    def test_calendar_without_attendance_never_working(self):
        self.team.work_calendar_id = self._calendar([])
        self.assertFalse(self.team.is_working_now(self.MON_10))

    def test_calendar_leave_blocks_working_hours(self):
        calendar = self._calendar([("0", 9, 17), ("1", 9, 17), ("2", 9, 17)])
        self.team.work_calendar_id = calendar
        self.assertTrue(self.team.is_working_now(self.MON_10))
        self.env["resource.calendar.leaves"].create(
            {
                "name": "Team Holiday",
                "calendar_id": calendar.id,
                "date_from": fields.Datetime.to_datetime("2026-11-23 00:00:00"),
                "date_to": fields.Datetime.to_datetime("2026-11-23 23:59:59"),
            }
        )
        self.assertFalse(self.team.is_working_now(self.MON_10))

    def test_number_calendar_overrides_team_calendar(self):
        self.team.work_calendar_id = self._calendar(
            [(str(day), 0, 24) for day in range(7)]
        )
        self.number.work_calendar_id = self._calendar([])
        self.assertFalse(self.number.is_working_now(self.MON_10))
        self.assertEqual(
            self.number.effective_work_calendar_id, self.number.work_calendar_id
        )
        self.number.work_calendar_id = False
        self.assertTrue(self.number.is_working_now(self.MON_10))
        self.assertEqual(
            self.number.effective_work_calendar_id, self.team.work_calendar_id
        )

    def test_routing_defers_outside_working_hours(self):
        self._set_presence(self.agent, "online")
        self._set_presence(self.agent_b, "online")
        self.team.work_calendar_id = self._calendar([])
        conversation = self._new_conversation()
        conversation.assign_available_agent()
        self.assertFalse(conversation.assigned_user_id)
        self.assertEqual(conversation.state, "unassigned")
        self.assertTrue(conversation.outside_working_hours)

    def test_retry_cron_assigns_when_hours_resume(self):
        self._set_presence(self.agent, "online")
        self._set_presence(self.agent_b, "online")
        self.team.work_calendar_id = self._calendar([])
        conversation = self._new_conversation()
        conversation.assign_available_agent()
        self.assertTrue(conversation.outside_working_hours)
        self.team.work_calendar_id = self._calendar(
            [(str(day), 0, 24) for day in range(7)]
        )
        assigned = self.Conversation.cron_assign_unassigned()
        self.assertEqual(assigned, 1)
        self.assertTrue(conversation.assigned_user_id)
        self.assertEqual(conversation.state, "open")
        self.assertFalse(conversation.outside_working_hours)

from datetime import timezone

from odoo import api, fields, models


class FlousflowWhatsappTeam(models.Model):
    _name = "flousflow.whatsapp.team"
    _description = "Flous Flow WhatsApp Team"
    _order = "company_id, name, id"
    _check_company_auto = True

    name = fields.Char(required=True, translate=True)
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        index=True,
        ondelete="cascade",
    )
    supervisor_ids = fields.Many2many(
        "res.users",
        "flousflow_whatsapp_team_supervisor_rel",
        "team_id",
        "user_id",
        string="Supervisors",
        domain="[('share', '=', False)]",
        check_company=True,
    )
    member_ids = fields.Many2many(
        "res.users",
        "flousflow_whatsapp_team_member_rel",
        "team_id",
        "user_id",
        string="Members",
        domain="[('share', '=', False)]",
        check_company=True,
    )
    work_calendar_id = fields.Many2one(
        "resource.calendar",
        string="Working Hours",
        check_company=True,
        domain="[('company_id', 'in', [company_id, False])]",
        # Working-hours routing (see is_working_now and
        # conversation.assign_available_agent): while the calendar says
        # the team is off duty, new conversations are NOT assigned to
        # an agent — they wait in the queue (state "unassigned",
        # outside_working_hours set) and the retry cron assigns them
        # when working hours resume. No calendar means "always on".
        help="Working hours for this team. Outside these hours new conversations wait in the queue instead of being assigned. Empty means the team is always on duty.",
    )
    active = fields.Boolean(default=True)

    _name_company_unique = models.Constraint(
        "UNIQUE(company_id, name)",
        "The WhatsApp team name must be unique per company.",
    )

    @api.model
    def _calendar_is_working(self, calendar, now=None):
        """True when ``calendar`` says the team is on duty at ``now``.

        ``now`` is a naive UTC datetime (fields.Datetime.now()).
        No calendar means always working. The check reads the
        calendar's attendance lines in the calendar's own timezone
        and honours calendar-wide leaves (resource.calendar.leaves
        with no resource). It deliberately does NOT call any
        resource.calendar working-hours helper: those helpers vary
        between Odoo versions and some need a resource, while the
        attendance lines are the stable data underneath them.
        """
        if not calendar:
            return True
        now = now or fields.Datetime.now()
        for leave in calendar.leave_ids.filtered(lambda item: not item.resource_id):
            if leave.date_from <= now <= leave.date_to:
                return False
        try:
            import pytz

            tz = pytz.timezone(calendar.tz or "UTC")
        except Exception:
            tz = None
        local = now.replace(tzinfo=timezone.utc).astimezone(tz) if tz else now
        weekday = str(local.weekday())
        hour = local.hour + local.minute / 60.0
        for attendance in calendar.attendance_ids:
            if attendance.dayofweek != weekday:
                continue
            # NOTE: no date_from/date_to guards here — Odoo 19's
            # resource.calendar.attendance has no such fields (they
            # were removed upstream; two-week calendars use week_type).
            # The previous guards raised AttributeError on EVERY
            # calendar that had attendance lines, breaking working-hours
            # routing outright.
            if attendance.hour_from <= hour < attendance.hour_to:
                return True
        return False

    def is_working_now(self, now=None):
        """True when this team's working-hours calendar is on duty."""
        self.ensure_one()
        return self._calendar_is_working(self.work_calendar_id, now=now)

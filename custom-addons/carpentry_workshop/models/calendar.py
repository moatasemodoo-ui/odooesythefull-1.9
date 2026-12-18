from datetime import timedelta

from odoo import api, fields, models

WEEKDAYS = [
    ('0', 'الإثنين'),
    ('1', 'الثلاثاء'),
    ('2', 'الأربعاء'),
    ('3', 'الخميس'),
    ('4', 'الجمعة'),
    ('5', 'السبت'),
    ('6', 'الأحد'),
]


class CarpentryOffDay(models.Model):
    _name = 'carpentry.off.day'
    _description = 'يوم عطلة أسبوعية'

    weekday = fields.Selection(WEEKDAYS, 'اليوم', required=True)

    _weekday_unique = models.Constraint('unique(weekday)', 'هذا اليوم مضاف مسبقاً.')

    @api.depends('weekday')
    def _compute_display_name(self):
        names = dict(WEEKDAYS)
        for rec in self:
            rec.display_name = names.get(rec.weekday, '')


class CarpentryHoliday(models.Model):
    _name = 'carpentry.holiday'
    _description = 'عطلة / إجازة'
    _order = 'date_from'

    name = fields.Char('الاسم', required=True)
    date_from = fields.Date('من', required=True)
    date_to = fields.Date('إلى')


class CarpentryCalendar(models.AbstractModel):
    _name = 'carpentry.calendar'
    _description = 'حساب أيام العمل'

    @api.model
    def get_rules(self):
        off = {int(w) for w in self.env['carpentry.off.day'].search([]).mapped('weekday')}
        holidays = [(h.date_from, h.date_to or h.date_from)
                    for h in self.env['carpentry.holiday'].search([])]
        return off, holidays

    @api.model
    def is_working(self, day, rules=None):
        off, holidays = rules or self.get_rules()
        if day.weekday() in off:
            return False
        return not any(a <= day <= b for a, b in holidays)

    @api.model
    def next_working(self, day, step=1, rules=None):
        rules = rules or self.get_rules()
        for _i in range(800):
            if self.is_working(day, rules):
                return day
            day += timedelta(days=step)
        return day

    @api.model
    def add_working_days(self, day, n, step=1, rules=None):
        rules = rules or self.get_rules()
        for _i in range(max(n, 0)):
            day = self.next_working(day + timedelta(days=step), step, rules)
        return day

    @api.model
    def count_working(self, start, end, rules=None):
        if not start or not end or end < start:
            return 0
        rules = rules or self.get_rules()
        total, day = 0, start
        while day <= end:
            if self.is_working(day, rules):
                total += 1
            day += timedelta(days=1)
        return total

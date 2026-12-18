from odoo import api, fields, models


class CarpentryTask(models.Model):
    _name = 'carpentry.task'
    _description = 'مهمة إنتاج'
    _order = 'date_start, id'

    order_id = fields.Many2one('carpentry.order', 'الطلب', required=True, ondelete='cascade')
    stage_id = fields.Many2one('carpentry.stage', 'المرحلة', required=True)
    worker_id = fields.Many2one('carpentry.worker', 'العامل')
    date_start = fields.Date('من')
    date_end = fields.Date('إلى')
    days = fields.Integer('أيام العمل', compute='_compute_days')
    wage = fields.Float('الأجر', compute='_compute_wage', store=True, readonly=False)
    paid = fields.Boolean('مدفوع', copy=False)
    conflict = fields.Boolean('تزاحم', compute='_compute_conflict')
    state = fields.Selection([
        ('todo', 'قيد الانتظار'),
        ('doing', 'جارية'),
        ('done', 'منتهية'),
    ], 'الحالة', default='todo')

    @api.depends('order_id.name', 'stage_id.name')
    def _compute_display_name(self):
        for task in self:
            task.display_name = '%s - %s' % (task.order_id.name or '', task.stage_id.name or '')

    @api.depends('date_start', 'date_end')
    def _compute_days(self):
        cal = self.env['carpentry.calendar']
        rules = cal.get_rules()
        for task in self:
            task.days = cal.count_working(task.date_start, task.date_end, rules)

    @api.depends('worker_id.daily_wage', 'date_start', 'date_end')
    def _compute_wage(self):
        cal = self.env['carpentry.calendar']
        rules = cal.get_rules()
        for task in self:
            days = cal.count_working(task.date_start, task.date_end, rules)
            task.wage = days * (task.worker_id.daily_wage or 0.0)

    @api.depends('worker_id', 'date_start', 'date_end', 'state')
    def _compute_conflict(self):
        for task in self:
            conflict = False
            if task.worker_id and task.date_start and task.date_end and task.state != 'done':
                domain = [
                    ('worker_id', '=', task.worker_id.id),
                    ('state', '!=', 'done'),
                    ('date_start', '<=', task.date_end),
                    ('date_end', '>=', task.date_start),
                ]
                origin_id = task._origin.id
                if origin_id:
                    domain.append(('id', '!=', origin_id))
                conflict = bool(self.env['carpentry.task'].search_count(domain))
            task.conflict = conflict

    @api.onchange('worker_id', 'date_start', 'date_end')
    def _onchange_worker_conflict(self):
        self._compute_conflict()
        if self.conflict:
            return {'warning': {
                'title': 'تزاحم في جدول العامل',
                'message': 'العامل %s لديه مهمة أخرى في نفس الفترة.' % self.worker_id.name,
            }}

    def action_start(self):
        self.write({'state': 'doing'})

    def action_done(self):
        self.write({'state': 'done'})
        for order in self.mapped('order_id'):
            if order.state == 'in_production' and order.task_ids \
                    and all(t.state == 'done' for t in order.task_ids):
                # via action_ready so the finished-goods stock receipt fires
                order.action_ready()

    def action_mark_paid(self):
        self.filtered(lambda t: t.state == 'done').write({'paid': True})

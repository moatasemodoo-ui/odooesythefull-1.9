from odoo import api, fields, models


class CarpentryWorker(models.Model):
    _name = 'carpentry.worker'
    _description = 'عامل / نجار'

    name = fields.Char('الاسم', required=True)
    phone = fields.Char('الهاتف')
    daily_wage = fields.Float('الأجر اليومي')
    active = fields.Boolean('نشط', default=True)
    task_ids = fields.One2many('carpentry.task', 'worker_id', 'المهام')
    wage_due = fields.Float('مستحق غير مدفوع', compute='_compute_wages')
    wage_paid = fields.Float('مدفوع', compute='_compute_wages')

    @api.depends('task_ids.wage', 'task_ids.paid', 'task_ids.state')
    def _compute_wages(self):
        for worker in self:
            done = worker.task_ids.filtered(lambda t: t.state == 'done')
            worker.wage_due = sum(done.filtered(lambda t: not t.paid).mapped('wage'))
            worker.wage_paid = sum(done.filtered(lambda t: t.paid).mapped('wage'))

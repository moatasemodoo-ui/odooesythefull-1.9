from odoo import api, fields, models


class MrpWorkorder(models.Model):
    _inherit = 'mrp.workorder'

    x_actual_duration_hours = fields.Float(
        string='Actual Duration (Hours)',
        compute='_compute_x_actual_work_cost',
        store=True,
        digits=(16, 2),
    )
    x_actual_labor_cost = fields.Monetary(
        string='Actual Labor Cost',
        compute='_compute_x_actual_work_cost',
        store=True,
        currency_field='x_cost_currency_id',
    )
    x_cost_currency_id = fields.Many2one(
        'res.currency',
        related='company_id.currency_id',
        readonly=True,
    )

    @api.depends('duration', 'costs_hour', 'workcenter_id.costs_hour', 'company_id')
    def _compute_x_actual_work_cost(self):
        for workorder in self:
            minutes = workorder.duration or 0.0
            hourly_cost = workorder.costs_hour or workorder.workcenter_id.costs_hour or 0.0
            workorder.x_actual_duration_hours = minutes / 60.0
            workorder.x_actual_labor_cost = (minutes / 60.0) * hourly_cost

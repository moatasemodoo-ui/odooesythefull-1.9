from odoo import api, fields, models


class PropertyMaintenanceRequest(models.Model):
    _name = 'property.maintenance.request'
    _description = 'Property Maintenance Request'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'priority desc, request_date desc, id desc'

    name = fields.Char(required=True, tracking=True)
    unit_id = fields.Many2one('real.estate.unit', ondelete='set null', tracking=True)
    project_id = fields.Many2one(related='unit_id.project_id', store=True)
    partner_id = fields.Many2one('res.partner', string='Requester', tracking=True)
    assigned_user_id = fields.Many2one('res.users', string='Assigned To', tracking=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    request_date = fields.Date(default=fields.Date.context_today, required=True)
    scheduled_date = fields.Date()
    priority = fields.Selection([('0', 'Normal'), ('1', 'High'), ('2', 'Urgent')], default='0', tracking=True)
    category_id = fields.Many2one('property.maintenance.category', required=True, ondelete='restrict')
    state = fields.Selection([
        ('new', 'New'), ('in_progress', 'In Progress'), ('waiting', 'Waiting'),
        ('done', 'Done'), ('cancelled', 'Cancelled'),
    ], default='new', required=True, tracking=True)
    description = fields.Html()
    project_task_id = fields.Many2one('project.task', string='Related Task', readonly=True, copy=False)

    @api.onchange('unit_id')
    def _onchange_unit_id(self):
        if self.unit_id:
            self.company_id = self.unit_id.company_id
            self.partner_id = self.unit_id.partner_id or self.partner_id

    def action_start(self):
        self.write({'state': 'in_progress'})

    def action_wait(self):
        self.write({'state': 'waiting'})

    def action_done(self):
        self.write({'state': 'done'})

    def action_create_task(self):
        self.ensure_one()
        project = self.unit_id.project_id.project_task_id
        if not project:
            project = self.env['project.project'].create({
                'name': self.unit_id.project_id.name if self.unit_id else self.name,
                'company_id': self.company_id.id,
            })
            if self.unit_id:
                self.unit_id.project_id.project_task_id = project
        task = self.env['project.task'].create({
            'name': self.name,
            'project_id': project.id,
            'user_ids': [(6, 0, self.assigned_user_id.ids)],
            'description': self.description or self.name,
        })
        self.project_task_id = task
        return {
            'type': 'ir.actions.act_window', 'name': task.name,
            'res_model': 'project.task', 'res_id': task.id, 'view_mode': 'form', 'target': 'current',
        }

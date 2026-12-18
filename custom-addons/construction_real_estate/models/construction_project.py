from odoo import api, fields, models, _


class ConstructionProject(models.Model):
    _name = 'construction.project'
    _description = 'Construction / Real Estate Project'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(required=True, tracking=True)
    code = fields.Char(default='New', readonly=True, copy=False, index=True)
    active = fields.Boolean(default=True)
    project_type_id = fields.Many2one('construction.project.type', required=True, tracking=True, ondelete='restrict')
    stage = fields.Selection([
        ('draft', 'Draft'), ('planning', 'Planning'), ('construction', 'Under Construction'),
        ('handover', 'Handover'), ('closed', 'Closed'),
    ], required=True, default='draft', tracking=True)
    partner_id = fields.Many2one('res.partner', string='Owner / Client', tracking=True)
    manager_id = fields.Many2one('res.users', string='Project Manager', default=lambda self: self.env.user)
    project_task_id = fields.Many2one('project.project', string='Odoo Project', copy=False)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    currency_id = fields.Many2one(related='company_id.currency_id', store=True, readonly=True)
    address = fields.Char()
    city = fields.Char()
    country_id = fields.Many2one('res.country')
    land_area = fields.Float(string='Land Area (m²)', tracking=True)
    start_date = fields.Date()
    planned_end_date = fields.Date()
    actual_end_date = fields.Date()
    progress = fields.Float(default=0, tracking=True, help='Manual project progress from 0 to 100 percent.')
    description = fields.Html()
    budget_amount = fields.Monetary(currency_field='currency_id', tracking=True)
    cost_line_ids = fields.One2many('construction.cost.line', 'project_id', string='Budget / Cost Items')
    unit_ids = fields.One2many('real.estate.unit', 'project_id', string='Units')
    unit_count = fields.Integer(compute='_compute_project_totals')
    available_unit_count = fields.Integer(compute='_compute_project_totals')
    planned_cost = fields.Monetary(compute='_compute_project_totals', currency_field='currency_id', store=True)
    sold_value = fields.Monetary(compute='_compute_project_totals', currency_field='currency_id', store=True)

    _code_company_unique = models.Constraint(
        'unique(code, company_id)',
        'Project code must be unique per company.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('code', 'New') == 'New':
                vals['code'] = self.env['ir.sequence'].next_by_code('construction.project') or 'New'
        return super().create(vals_list)

    @api.depends('cost_line_ids.total_cost', 'unit_ids', 'unit_ids.state', 'unit_ids.sale_price')
    def _compute_project_totals(self):
        for project in self:
            project.unit_count = len(project.unit_ids)
            project.available_unit_count = len(project.unit_ids.filtered(lambda unit: unit.state == 'available'))
            project.planned_cost = sum(project.cost_line_ids.mapped('total_cost'))
            project.sold_value = sum(project.unit_ids.filtered(lambda unit: unit.state == 'sold').mapped('sale_price'))

    def action_open_tasks(self):
        self.ensure_one()
        if not self.project_task_id:
            project = self.env['project.project'].create({'name': self.name, 'company_id': self.company_id.id})
            self.project_task_id = project
        return {
            'type': 'ir.actions.act_window', 'name': _('Project Tasks'),
            'res_model': 'project.task', 'view_mode': 'list,form',
            'domain': [('project_id', '=', self.project_task_id.id)],
            'context': {'default_project_id': self.project_task_id.id},
        }

    def action_view_units(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Property Units'),
            'res_model': 'real.estate.unit', 'view_mode': 'list,form',
            'domain': [('project_id', '=', self.id)],
            'context': {'default_project_id': self.id},
        }

    def action_start_construction(self):
        self.write({'stage': 'construction'})

    def action_mark_handover(self):
        self.write({'stage': 'handover'})

    def action_close(self):
        self.write({'stage': 'closed'})

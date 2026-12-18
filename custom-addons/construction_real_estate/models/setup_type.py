from odoo import fields, models


class ConstructionProjectType(models.Model):
    _name = 'construction.project.type'
    _description = 'Construction Project Type'
    _order = 'sequence, name'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _code_company_unique = models.Constraint(
        'unique(code, company_id)',
        'Project type code must be unique per company.',
    )


class RealEstateUnitType(models.Model):
    _name = 'real.estate.unit.type'
    _description = 'Real Estate Unit Type'
    _order = 'sequence, name'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    is_residential = fields.Boolean(default=False)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _code_company_unique = models.Constraint(
        'unique(code, company_id)',
        'Unit type code must be unique per company.',
    )


class ConstructionCostCategory(models.Model):
    _name = 'construction.cost.category'
    _description = 'Construction Cost Category'
    _order = 'sequence, name'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _code_company_unique = models.Constraint(
        'unique(code, company_id)',
        'Cost category code must be unique per company.',
    )


class PropertyMaintenanceCategory(models.Model):
    _name = 'property.maintenance.category'
    _description = 'Property Maintenance Category'
    _order = 'sequence, name'

    sequence = fields.Integer(default=10)
    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True)
    active = fields.Boolean(default=True)
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    _code_company_unique = models.Constraint(
        'unique(code, company_id)',
        'Maintenance category code must be unique per company.',
    )

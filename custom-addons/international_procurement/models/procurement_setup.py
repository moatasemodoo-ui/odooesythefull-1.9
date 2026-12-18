from odoo import fields, models


class InternationalProcurementCategory(models.Model):
    _name = 'international.procurement.category'
    _description = 'International Procurement Category'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text(translate=True)


class InternationalIncoterm(models.Model):
    _name = 'international.incoterm'
    _description = 'International Trade Term'
    _order = 'code'

    name = fields.Char(required=True, translate=True)
    code = fields.Char(required=True, size=3)
    description = fields.Text(translate=True)
    active = fields.Boolean(default=True)
    _international_incoterm_code_uniq = models.Constraint(
        'unique(code)',
        'Incoterm code must be unique.',
    )


class InternationalPort(models.Model):
    _name = 'international.port'
    _description = 'International Port'
    _order = 'country_id, name'

    name = fields.Char(required=True, translate=True)
    code = fields.Char()
    country_id = fields.Many2one('res.country', required=True, ondelete='restrict')
    port_type = fields.Selection([('sea', 'Sea Port'), ('air', 'Airport'), ('land', 'Land Border')], default='sea', required=True)
    active = fields.Boolean(default=True)
    notes = fields.Text()


class InternationalProcurementType(models.Model):
    _name = 'international.procurement.type'
    _description = 'Procurement Type'
    _order = 'sequence, name'

    name = fields.Char(required=True, translate=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    require_tender = fields.Boolean(default=False)
    notes = fields.Text(translate=True)

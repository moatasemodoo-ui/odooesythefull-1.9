from odoo import fields, models


class CarpentryStage(models.Model):
    _name = 'carpentry.stage'
    _description = 'مرحلة إنتاج'
    _order = 'sequence, id'

    name = fields.Char('المرحلة', required=True)
    sequence = fields.Integer('الترتيب', default=10)
    duration_days = fields.Integer('المدة (أيام عمل)', default=1)
    active = fields.Boolean('نشط', default=True)

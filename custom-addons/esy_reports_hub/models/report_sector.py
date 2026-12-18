# -*- coding: utf-8 -*-
from odoo import fields, models


class EsyReportSector(models.Model):
    _name = 'esy.report.sector'
    _description = 'Reports Hub Sector'
    _order = 'sequence, id'

    name = fields.Char('Name', required=True, translate=True)
    sequence = fields.Integer('Sequence', default=10)
    icon = fields.Char(
        'Icon', default='fa fa-folder-open',
        help='Font Awesome class shown on the hub cards of this sector.')
    active = fields.Boolean('Active', default=True)

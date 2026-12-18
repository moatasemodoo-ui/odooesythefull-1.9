# -*- coding: utf-8 -*-
from odoo import _, api, fields, models


class EsyClinicMedicine(models.Model):
    """Clinic medicine list (قائمة أدوية العيادة).

    Stage 2 (19.0.4.0.0), research amendment: a LIGHT list built
    from usage — prescription lines pick a medicine with
    autocomplete, and a new name typed at the desk creates the
    entry on the fly. Deliberately no drug catalog, no interaction
    checks, no stock: those are pharmacy/hospital scope.
    """

    _name = 'esy.clinic.medicine'
    _description = 'دواء العيادة'
    _order = 'name'

    name = fields.Char(string='اسم الدواء', required=True, index=True)
    line_count = fields.Integer(
        string='مرات الوصف', compute='_compute_line_count')

    def _compute_line_count(self):
        Line = self.env['esy.clinic.prescription.line']
        for med in self:
            med.line_count = Line.search_count(
                [('medicine_id', '=', med.id)])

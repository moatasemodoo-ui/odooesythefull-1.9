# -*- coding: utf-8 -*-
from odoo import api, fields, models


class EsyClinicVisitLine(models.Model):
    """Visit service line (سطر خدمة الزيارة).

    Stage 3 (19.0.5.0.0), research correction: a visit bills
    SEVERAL services (كشف + إجراء + خدمة إضافية), and the invoice
    is built from these lines — never a single hardcoded service.
    """

    _name = 'esy.clinic.visit.line'
    _description = 'سطر خدمة زيارة'
    _order = 'id'

    visit_id = fields.Many2one(
        'esy.clinic.visit', string='الزيارة', required=True,
        ondelete='cascade', index=True)
    service_id = fields.Many2one(
        'esy.clinic.service', string='الخدمة', required=True,
        ondelete='restrict')
    name = fields.Char(
        string='الوصف', related='service_id.name', store=True,
        readonly=True)
    doctor_id = fields.Many2one(
        related='visit_id.doctor_id', string='الطبيب',
        store=True, readonly=True)
    patient_id = fields.Many2one(
        related='visit_id.patient_id', string='المريض',
        store=True, readonly=True)
    visit_date = fields.Datetime(
        related='visit_id.date', string='تاريخ الزيارة',
        store=True, readonly=True)
    visit_state = fields.Selection(
        related='visit_id.state', string='حالة الزيارة',
        store=True, readonly=True)
    quantity = fields.Float(string='الكمية', default=1.0)
    price_unit = fields.Float(string='السعر')
    price_subtotal = fields.Float(
        string='المجموع', compute='_compute_subtotal', store=True)

    @api.depends('quantity', 'price_unit')
    def _compute_subtotal(self):
        for line in self:
            line.price_subtotal = line.quantity * line.price_unit

    @api.onchange('service_id')
    def _onchange_service_price(self):
        if self.service_id:
            self.price_unit = self.service_id.price

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('service_id') and not vals.get('price_unit'):
                service = self.env['esy.clinic.service'].browse(
                    vals['service_id'])
                vals['price_unit'] = service.price
        return super().create(vals_list)

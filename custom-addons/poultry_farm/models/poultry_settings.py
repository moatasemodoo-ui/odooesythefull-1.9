# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PoultrySettings(models.TransientModel):
    """Poultry farm settings (res.config.settings).

    Stored in ir.config_parameter so they survive upgrades:
      poultry_farm.warehouse_id          primary poultry warehouse
      poultry_farm.showroom_location_id  showroom stock location
      poultry_farm.pos_config_id         POS config selling showroom stock

    When both a showroom location and a POS config are set, saving the
    settings points the POS config's picking type at the showroom
    location, so the POS sells from showroom stock.
    """
    _inherit = 'res.config.settings'

    poultry_warehouse_id = fields.Many2one(
        'stock.warehouse', string='Poultry Warehouse',
        help='المستودع الذي تسحب منه المزرعة العلف واللقاحات والأدوية، والذي يدخل إليه البيض في المخزون. العنابر والدفعات التي ليس لها مستودع خاص تستخدم هذا المستودع.')
    poultry_showroom_location_id = fields.Many2one(
        'stock.location', string='Showroom Location',
        domain=[('usage', '=', 'internal')],
        help='موقع المخزون الداخلي للمعرض. الدجاج الحي المنقول من المزرعة إلى المعرض يبقى هنا حتى يُباع عبر نقطة البيع.')
    poultry_pos_config_id = fields.Many2one(
        'pos.config', string='Point of Sale',
        help='نقطة البيع التي تبيع مخزون المعرض. حفظ هذه الإعدادات يجعل مصدر مخزون نقطة البيع هو موقع المعرض أعلاه.')

    @api.model
    def get_values(self):
        res = super().get_values()
        params = self.env['ir.config_parameter'].sudo()
        res.update(
            poultry_warehouse_id=int(
                params.get_param('poultry_farm.warehouse_id', default=0)
                or 0) or False,
            poultry_showroom_location_id=int(
                params.get_param('poultry_farm.showroom_location_id',
                                 default=0) or 0) or False,
            poultry_pos_config_id=int(
                params.get_param('poultry_farm.pos_config_id',
                                 default=0) or 0) or False,
        )
        return res

    def set_values(self):
        super().set_values()
        params = self.env['ir.config_parameter'].sudo()
        params.set_param('poultry_farm.warehouse_id',
                         self.poultry_warehouse_id.id or '')
        params.set_param('poultry_farm.showroom_location_id',
                         self.poultry_showroom_location_id.id or '')
        params.set_param('poultry_farm.pos_config_id',
                         self.poultry_pos_config_id.id or '')
        self._apply_showroom_to_pos()

    def _apply_showroom_to_pos(self):
        """Point the chosen POS picking type at the showroom location."""
        pos = self.poultry_pos_config_id
        showroom = self.poultry_showroom_location_id
        if not pos or not showroom or not pos.picking_type_id:
            return
        picking_type = pos.picking_type_id
        if picking_type.default_location_src_id != showroom:
            picking_type.write(
                {'default_location_src_id': showroom.id})

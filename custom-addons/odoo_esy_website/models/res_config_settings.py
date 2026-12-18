# -*- coding: utf-8 -*-
from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    # All four fields are plain config parameters: they ship empty,
    # and the website renders «غير محدد» for every empty slot. The
    # owner fills them here, once the values are decided, with no
    # code change (owner rule 2026-11-30).
    esy_website_price_basic = fields.Char(
        string='Basic Package Price',
        config_parameter='esy_website.price_basic',
        help='Shown on the Packages page for the Basic package. '
             'Leave empty to display «غير محدد» (Not specified).',
    )
    esy_website_price_commercial = fields.Char(
        string='Commercial Package Price',
        config_parameter='esy_website.price_commercial',
        help='Shown on the Packages page for the Commercial package. '
             'Leave empty to display «غير محدد» (Not specified).',
    )
    esy_website_price_full = fields.Char(
        string='Full Package Price',
        config_parameter='esy_website.price_full',
        help='Shown on the Packages page for the Full package. '
             'Leave empty to display «غير محدد» (Not specified).',
    )
    esy_website_price_currency = fields.Char(
        string='Price Currency Label',
        config_parameter='esy_website.price_currency',
        help='Currency label printed next to every filled price '
             '(for example: ريال / شهر). Leave empty for no label.',
    )
    esy_website_public_number = fields.Char(
        string='Public Contact Number',
        config_parameter='esy_website.public_number',
        help='A public sales number for the website only. While it '
             'is empty, the contact page shows «غير محدد» and no '
             'WhatsApp button appears anywhere on the site. Never '
             'enter the paired system number here (owner decision '
             '2026-11-30: the system number is not published).',
    )
    esy_website_requests_notify_user_id = fields.Many2one(
        'res.users',
        string='Website Requests Notification User',
        config_parameter='esy_website.requests_notify_user_id',
        help='This user receives an activity (a to-do in the top bar) '
             'for every new request sent from the website forms, and '
             'all of them are listed under CRM ← «طلبات الموقع». '
             'Leave empty to notify the first Administration user.',
    )

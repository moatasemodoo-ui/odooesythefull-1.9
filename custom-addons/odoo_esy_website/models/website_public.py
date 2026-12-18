# -*- coding: utf-8 -*-
import re
from urllib.parse import quote

from odoo import api, models

# Owner rule (2026-11-30): undecided values live ONLY in these
# config parameters, ship empty, and render «غير محدد» while unset.
PRICE_PARAMETERS = {
    'price_basic': 'esy_website.price_basic',
    'price_commercial': 'esy_website.price_commercial',
    'price_full': 'esy_website.price_full',
    'currency': 'esy_website.price_currency',
}
PUBLIC_NUMBER_PARAMETER = 'esy_website.public_number'

# Prefilled WhatsApp messages per site section (v2, adopted from the
# owner's promotion plan: a different ready message per placement, so
# the team knows where the chat came from). Used only when the owner
# has set a public number; while unset, WhatsApp CTAs route to the
# demo/contact pages instead — no number is ever invented here.
WHATSAPP_MESSAGES = {
    'general': 'مرحباً، أريد الاستفسار عن Odoo.ESY',
    'packages': 'مرحباً، أريد الاستفسار عن باقات Odoo.ESY — اسم شركتي: ',
    'custom': 'مرحباً، أريد نظاماً مخصّصاً لشركتي على حسب طلباتي — نشاط شركتي: ',
    'demo': 'مرحباً، أريد حجز عرض توضيحي لـ Odoo.ESY',
    'feature': 'مرحباً، أريد طلب ميزة / إضافة في Odoo.ESY: ',
    'whatsapp': 'مرحباً، أريد معرفة المزيد عن صندوق واتساب الجماعي في Odoo.ESY',
    'general_en': 'Hello, I would like to ask about Odoo.ESY',
    'packages_en': 'Hello, I would like to ask about Odoo.ESY packages — my company: ',
    'custom_en': 'Hello, I want a system customised for my company — my business is: ',
}


class EsyWebsitePublic(models.AbstractModel):
    """Whitelisted, read-only access to the site's public slots.

    QWeb templates call get_slots() server-side; the public user
    never reads ir.config_parameter directly. Only the keys above
    are ever exposed.
    """

    _name = 'odoo_esy.website.public'
    _description = 'Odoo.ESY Website public slots'

    @api.model
    def get_slots(self):
        params = self.env['ir.config_parameter'].sudo()

        def _get(key):
            return (params.get_param(key) or '').strip()

        slots = {slot: _get(param) for slot, param in PRICE_PARAMETERS.items()}
        number = _get(PUBLIC_NUMBER_PARAMETER)
        slots['public_number'] = number
        digits = re.sub(r'\D', '', number)
        slots['whatsapp_url'] = 'https://wa.me/%s' % digits if digits else ''
        return slots

    @api.model
    def whatsapp_link(self, key='general'):
        """wa.me link with the section's prefilled message.

        Returns '' while the public number is unset — templates then
        fall back to /demo or /contact. The paired system number is
        never used here (owner decision: it is never published).
        """
        number = (self.env['ir.config_parameter'].sudo().get_param(
            PUBLIC_NUMBER_PARAMETER) or '').strip()
        digits = re.sub(r'\D', '', number)
        if not digits:
            return ''
        message = WHATSAPP_MESSAGES.get(key) or WHATSAPP_MESSAGES['general']
        return 'https://wa.me/%s?text=%s' % (digits, quote(message))

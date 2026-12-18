# -*- coding: utf-8 -*-
"""Apply the Arabic homepage meta on upgrades to 19.0.2.0.0.

Mirrors odoo_esy_website._apply_homepage_meta (kept inline so the
migration never depends on the new code being importable in the
migration context): the served homepage is the website-specific
page record (no xmlid), which data/pages.xml cannot target.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    pages = env['website.page'].search([('url', '=', '/')])
    if pages:
        pages.write({
            'website_meta_title':
                'Odoo.ESY — نظام إدارة أعمال عربي متكامل',
            'website_meta_description':
                'Odoo.ESY: محاسبة ومبيعات ومخزون وموظفون وواتساب مدمج '
                'ومساعد ذكي وقطاعات متخصصة — للشركات المتوسطة والناشئة '
                'في اليمن والمنطقة.',
        })

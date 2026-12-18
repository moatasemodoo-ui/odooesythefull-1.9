# -*- coding: utf-8 -*-
import base64
import os

from . import models


def _apply_homepage_meta(env):
    """Arabic meta title/description on EVERY page serving '/'.

    A website-specific homepage record (no xmlid, created when the
    website record is set up) shadows the generic
    ``website.homepage_page`` record that data/pages.xml updates, so
    the data record alone leaves the served homepage titled «Home»
    (specialist review, 2026-11-30). Writing to all '/' pages covers
    both. Called from post_init_hook (fresh installs) and from the
    19.0.2.0.0 post-migration (upgrades).
    """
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


def post_init_hook(env):
    """Set the website favicon from the final logo pack.

    Source: static/img/favicon.ico (owner-approved logo pack,
    concept A «Tile-e», 2026-11-30); falls back to the icon PNG.
    """
    _apply_homepage_meta(env)
    img_dir = os.path.join(os.path.dirname(__file__), 'static', 'img')
    for name in ('favicon.ico', 'icon.png'):
        path = os.path.join(img_dir, name)
        if os.path.exists(path):
            with open(path, 'rb') as fh:
                favicon = base64.b64encode(fh.read())
            env['website'].search([]).write({'favicon': favicon})
            return

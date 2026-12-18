# -*- coding: utf-8 -*-
"""19.0.2.1.0: Arabic package display names.

The three seed packages carry bilingual source names («الأساسية — Basic»)
whose pre-19.0.2.1.0 Arabic translation was the bilingual string itself.
Translation loading never overwrites an existing translation on upgrade
(overwrite=False, and the records are noupdate), so set the pure-Arabic
ar values directly for every active Arabic language. Idempotent; only
touches records whose current Arabic value is still the bilingual echo.
"""
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)

_AR_NAMES = {
    "basic": "الأساسية",
    "commercial": "التجارية",
    "full": "الشاملة",
}


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    langs = [lang.code for lang in env["res.lang"].search(
        [("code", "in", ["ar_001", "ar"]), ("active", "=", True)])]
    if not langs:
        return
    packages = env["esy.saas.package"].search(
        [("code", "in", list(_AR_NAMES))])
    for package in packages:
        target = _AR_NAMES[package.code]
        for lang in langs:
            current = package.with_context(lang=lang).name
            source = package.with_context(lang="en_US").name
            if current != target and current in (source, package.name):
                package.with_context(lang=lang).write({"name": target})
                _logger.info(
                    "esy_saas_manager 19.0.2.1.0: package %s name[%s] -> %s",
                    package.code, lang, target)

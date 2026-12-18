# -*- coding: utf-8 -*-
from . import models


def post_init_hook(env):
    """Owner rule (2026-11-27): every company gets the workshop's own
    warehouse «مستودع المنجرة» and cash journal «يومية المنجرة».
    Idempotent find-or-create; the same ensure runs lazily from the
    order/payment flows, so companies created later are covered too.
    """
    setup = env['carpentry.workshop.setup']
    for company in env['res.company'].search([]):
        setup.ensure_all(company)

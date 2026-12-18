# -*- coding: utf-8 -*-
from . import models
from . import wizard


def _post_init_apply_store_profile(env):
    """Default profile is Supermarket (full): grant the full-mode
    group to existing supermarket users so nothing is hidden on a
    fresh install. Switching a company to the Grocery profile later
    revokes it again via the company action."""
    companies = env['res.company'].search([])
    for company in companies:
        company.action_apply_store_profile()

# -*- coding: utf-8 -*-
from . import models


def _post_init_hook(env):
    """Structural backstop for the one-live-subscription rule.

    The ORM constraint gives the friendly error in the common
    path, but only a database-level partial unique index makes
    two concurrent creates unable to both commit a live
    subscription for the same tenant."""
    env.cr.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS "
        "esy_saas_subscription_one_live_per_tenant "
        "ON esy_saas_subscription (tenant_id) "
        "WHERE state != 'cancelled'")

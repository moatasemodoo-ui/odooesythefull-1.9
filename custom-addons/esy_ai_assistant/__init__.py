# -*- coding: utf-8 -*-
from . import models
from . import controllers


def post_init_hook(env):
    """Place the daily summary cron at the configured hour right away
    (its data record alone would first fire at install time + 1 day).
    reschedule_cron is fully guarded and never raises."""
    env["esy.ai.summary.log"].reschedule_cron()

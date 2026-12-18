# -*- coding: utf-8 -*-
def post_init_hook(env):
    """Create the farm stock-movement saved action when (and only when)
    the poultry module's farm locations exist in this database."""
    env['esy.report.entry']._ensure_farm_stock_action()

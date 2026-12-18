# -*- coding: utf-8 -*-
"""esy_clinic 19.0.1.0.0 -> 19.0.2.0.0.

The placeholder («قيد التطوير») is replaced by the real clinic
appointment system: drop the placeholder's records and grant the
clinic manager group to the system administrators so the app tile
stays reachable for them.
"""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    from odoo import SUPERUSER_ID, api

    env = api.Environment(cr, SUPERUSER_ID, {})
    data = env['ir.model.data']
    for xmlid in ('placeholder_main', 'action_esy_clinic_placeholder',
                  'view_esy_clinic_placeholder_form'):
        rec = data.search([
            ('module', '=', 'esy_clinic'), ('name', '=', xmlid)], limit=1)
        if rec and rec.res_id:
            model = env.get(rec.model)
            if model is not None:
                try:
                    model.browse(rec.res_id).unlink()
                except Exception:
                    _logger.info(
                        'esy_clinic migration: could not drop %s', xmlid)
            rec.unlink()
    managers = env.ref(
        'esy_clinic.group_esy_clinic_manager', raise_if_not_found=False)
    admins = env.ref('base.group_system', raise_if_not_found=False)
    if managers and admins:
        for user in admins.user_ids:
            user.write({'group_ids': [(4, managers.id)]})

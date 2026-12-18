# -*- coding: utf-8 -*-
"""19.0.3.0.0: backfill the new patient file number (CL-…) for
patients created before the sequence existed."""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    patients = env['esy.clinic.patient'].search(
        [('file_no', '=', False)], order='id')
    for patient in patients:
        patient.file_no = env['ir.sequence'].next_by_code(
            'esy.clinic.patient')
    cr.commit()

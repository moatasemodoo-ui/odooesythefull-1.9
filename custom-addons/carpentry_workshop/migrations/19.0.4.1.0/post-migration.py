# -*- coding: utf-8 -*-
"""19.0.4.1.0: carpentry.order gained «دفتر اليومية» (journal_id).

Backfill orders created before this version with the journal their
payments already resolved to — the workshop cash journal MNJ of the
order's company (ensure_journal, find-or-create, idempotent) — so
existing orders display and behave exactly as their payment history
already does.  Posted payments/entries are never touched.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        # Fresh install: no orders exist yet.
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    setup = env['carpentry.workshop.setup']
    orders = env['carpentry.order'].search([('journal_id', '=', False)])
    for order in orders:
        company = order.company_id or env.company
        order.journal_id = setup.ensure_journal(company)

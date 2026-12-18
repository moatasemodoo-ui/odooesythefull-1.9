# -*- coding: utf-8 -*-
"""Workshop setup — owner rule (2026-11-27): the carpentry workshop
runs on ONE dedicated warehouse and ONE dedicated cash journal.

Per company, idempotently (find-or-create, safe to call any time):

* Warehouse «مستودع المنجرة» (code MNJ) with three child locations
  under its view location:
    - «الخامات»  (internal)   — raw materials store
    - «الإنتاج»  (production) — work in progress
    - «المعرض»   (internal)   — finished goods showroom
  All carpentry stock automation flows between these three.
* Cash journal «يومية المنجرة» (code MNJ), created the standard
  Odoo 19 way (ORM create auto-creates its liquidity account), with
  its payment method lines' outstanding account set to the journal's
  own liquidity account — the direct-to-cash pattern — so a posted
  customer receipt lands on the journal balance immediately (and on
  the accounting dashboard journal card) without waiting for a
  statement reconciliation.
* Bank journal «محفظة المنجرة» (code MNJW) — the workshop e-wallet,
  same find-or-create + direct pattern (owner addition 2026-11-27:
  «باقي دفتر اليوميه في المنجره: تحويل محفظه»).  A carpentry
  payment may be registered into either journal; the transfer
  wizard moves money between them (or any company journal).
"""
from odoo import api, models

WAREHOUSE_CODE = 'MNJ'
WAREHOUSE_NAME = 'مستودع المنجرة'
RAW_NAME = 'الخامات'
PROD_NAME = 'الإنتاج'
SHOWROOM_NAME = 'المعرض'
JOURNAL_CODE = 'MNJ'
JOURNAL_NAME = 'يومية المنجرة'
WALLET_CODE = 'MNJW'
WALLET_NAME = 'محفظة المنجرة'


class CarpentryWorkshopSetup(models.AbstractModel):
    _name = 'carpentry.workshop.setup'
    _description = 'إعداد مستودع ويومية المنجرة'

    @api.model
    def ensure_warehouse(self, company):
        """Return (warehouse, raw, production, showroom)."""
        Warehouse = self.env['stock.warehouse']
        warehouse = Warehouse.search([
            ('code', '=', WAREHOUSE_CODE),
            ('company_id', '=', company.id)], limit=1)
        if not warehouse:
            warehouse = Warehouse.create({
                'name': WAREHOUSE_NAME,
                'code': WAREHOUSE_CODE,
                'company_id': company.id,
            })
        Location = self.env['stock.location']
        found = {}
        for key, name, usage in (
                ('raw', RAW_NAME, 'internal'),
                ('production', PROD_NAME, 'production'),
                ('showroom', SHOWROOM_NAME, 'internal')):
            location = Location.search([
                ('location_id', '=', warehouse.view_location_id.id),
                ('name', '=', name)], limit=1)
            if not location:
                location = Location.create({
                    'name': name,
                    'usage': usage,
                    'location_id': warehouse.view_location_id.id,
                    'company_id': company.id,
                })
            found[key] = location
        return warehouse, found['raw'], found['production'], found['showroom']

    @api.model
    def _ensure_journal(self, company, name, code, jtype):
        Journal = self.env['account.journal']
        journal = Journal.search([
            ('code', '=', code),
            ('type', '=', jtype),
            ('company_id', '=', company.id)], limit=1)
        if not journal:
            journal = Journal.create({
                'name': name,
                'code': code,
                'type': jtype,
                'company_id': company.id,
            })
        # Direct pattern: receipts/payments post straight onto the
        # journal's liquidity account (the payment method lines'
        # outstanding account IS the liquidity account), so the
        # journal balance — and its accounting dashboard card —
        # reflects workshop money the moment a payment is posted,
        # without waiting for a statement reconciliation.
        if journal.default_account_id:
            method_lines = journal.inbound_payment_method_line_ids \
                + journal.outbound_payment_method_line_ids
            for line in method_lines:
                if line.payment_account_id != journal.default_account_id:
                    line.payment_account_id = journal.default_account_id
        return journal

    @api.model
    def ensure_journal(self, company):
        """Return the workshop cash journal «يومية المنجرة»."""
        return self._ensure_journal(
            company, JOURNAL_NAME, JOURNAL_CODE, 'cash')

    @api.model
    def ensure_wallet_journal(self, company):
        """Return the workshop e-wallet journal «محفظة المنجرة»."""
        return self._ensure_journal(
            company, WALLET_NAME, WALLET_CODE, 'bank')

    @api.model
    def ensure_journals(self, company):
        """Return (cash journal, wallet journal) of the workshop."""
        return (self.ensure_journal(company),
                self.ensure_wallet_journal(company))

    @api.model
    def ensure_all(self, company):
        self.ensure_warehouse(company)
        self.ensure_journals(company)

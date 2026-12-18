# -*- coding: utf-8 -*-
# Item 7 (2026-12-13): scrap / manufacturing-waste accounting setup.
# Findings this fixes: the inventory-usage (scrap) location had NO
# valuation account, so Odoo 19 stock_account never created a journal
# entry for a scrap (verified: the one live scrap SP/00001, value
# 128.33, has no account move); and there were no scrap reason tags
# at all.  This hook is idempotent: it only fills what is missing and
# never overwrites an account the user configured.
import logging

from odoo import Command

_logger = logging.getLogger(__name__)

SCRAP_REASONS = [
    ("Damaged", "تالف / متضرر"),
    ("Expired", "منتهي الصلاحية"),
    ("Manufacturing waste", "هالك تصنيع"),
    ("Quality reject", "رفض جودة"),
    ("Broken", "مكسور"),
    ("Theft / Loss", "فقد / سرقة"),
    ("Other", "أخرى"),
]
LOSS_ACCOUNT_CODE = "610100"
LOSS_ACCOUNT_NAME = "Inventory Loss - Scrap & Waste"
LOSS_ACCOUNT_NAME_AR = "خسائر المخزون - التالف ومخلفات التصنيع"


def ensure_scrap_waste_setup(env):
    # 1) Reason tags (translatable names; Arabic set when ar is active).
    Tag = env["stock.scrap.reason.tag"].with_context(lang="en_US")
    ar_active = bool(env["res.lang"].search(
        [("code", "=", "ar_001"), ("active", "=", True)], limit=1))
    for seq, (name_en, name_ar) in enumerate(SCRAP_REASONS, start=10):
        tag = Tag.search([("name", "=", name_en)], limit=1)
        if not tag:
            tag = Tag.create({"name": name_en, "sequence": seq})
        if ar_active:
            tag.with_context(lang="ar_001").write({"name": name_ar})

    # 2) Dedicated inventory-loss account + scrap-location valuation.
    #    stock_account posts Dr <dest location valuation account> /
    #    Cr <stock valuation> for a scrap, but only when the scrap
    #    location carries a valuation account and the product category
    #    is valued in real time.
    Account = env["account.account"].sudo()
    Location = env["stock.location"].sudo()
    for company in env["res.company"].search([]):
        account = Account.search([
            ("code", "=", LOSS_ACCOUNT_CODE),
            ("company_ids", "in", company.id),
        ], limit=1)
        if not account:
            account = Account.create({
                "name": LOSS_ACCOUNT_NAME,
                "code": LOSS_ACCOUNT_CODE,
                "account_type": "expense",
                "company_ids": [Command.set([company.id])],
            })
            if ar_active:
                account.with_context(lang="ar_001").write(
                    {"name": LOSS_ACCOUNT_NAME_AR})
            _logger.info("MCC item7: created loss account %s for %s",
                         LOSS_ACCOUNT_CODE, company.name)
        locations = Location.search([
            ("usage", "=", "inventory"),
            ("company_id", "=", company.id),
            ("valuation_account_id", "=", False),
        ])
        if locations:
            locations.write({"valuation_account_id": account.id})
            _logger.info(
                "MCC item7: scrap location(s) %s now post scrap loss "
                "to %s", locations.mapped("complete_name"),
                LOSS_ACCOUNT_CODE)


def post_init_hook(env):
    ensure_scrap_waste_setup(env)

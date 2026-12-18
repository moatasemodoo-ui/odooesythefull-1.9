# -*- coding: utf-8 -*-
"""Upgrade hygiene for documents extracted under < 19.0.1.1.0.

Versions before 19.0.1.1.0 could leave an 'extracted' document with
a consent tick leaked from an earlier read, silently dropped lines
counted as zero, and no record of an unreadable date — such a
document would pass the new creation gates vacuously. Send every
in-flight document back to 'draft' (its file is untouched) so it is
re-extracted under the new rules before any bill can be created.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE esy_bill_ocr_document
           SET state = 'draft',
               create_new_partner = FALSE,
               confirm_totals_mismatch = FALSE,
               confirm_incomplete_lines = FALSE,
               confirm_currency_mismatch = FALSE
         WHERE state = 'extracted'
        """
    )

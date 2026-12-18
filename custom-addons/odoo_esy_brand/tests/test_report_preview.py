# SPDX-License-Identifier: LGPL-3.0-or-later
import re

from odoo.tests import TransactionCase, tagged

TIMESTAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")


@tagged("post_install", "-at_install")
class TestEsyReportPreviewTimestamp(TransactionCase):
    """Report-preview timestamp fix (19.0.6.3.0): the brand report
    footer's ``context_timestamp(...)`` exists only in report-action
    renders (``ir.actions.report._render_template`` injects it). The
    document-layout wizard preview renders through
    ``ir.ui.view._render_template`` directly and crashed with
    ``KeyError: 'context_timestamp'`` — the error dialog the owner
    hit while printing/sending an invoice. Brand now mirrors the
    injection for direct view renders, without overriding a value
    the caller already provided."""

    def _make_wizard(self):
        wizard = self.env["base.document.layout"].create(
            {"company_id": self.env.company.id}
        )
        if not wizard.report_layout_id:
            wizard.report_layout_id = self.env.ref("web.external_layout_standard").id
        return wizard

    def test_document_layout_preview_renders(self):
        wizard = self._make_wizard()
        preview = wizard.preview
        self.assertTrue(preview, "document layout preview should render HTML")
        self.assertRegex(
            preview,
            TIMESTAMP_RE,
            "brand footer print timestamp should appear in the preview",
        )

    def test_report_action_render_keeps_its_own_timestamp(self):
        # The report-action path pre-injects context_timestamp; the
        # brand guard must leave that value alone and the render of
        # the same preview template must still succeed with a
        # timestamp in the footer.
        wizard = self._make_wizard()
        values = wizard._get_render_information(wizard._get_asset_style())
        html = self.env["ir.actions.report"]._render_template(
            "web.report_invoice_wizard_preview", values
        )
        if isinstance(html, bytes):
            html = html.decode()
        self.assertRegex(html, TIMESTAMP_RE)

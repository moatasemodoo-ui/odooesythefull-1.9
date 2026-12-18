# SPDX-License-Identifier: LGPL-3.0-or-later
from odoo import fields, models


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    def _render_template(self, template, values=None):
        """Supply ``context_timestamp`` to direct view renders.

        Report layouts print the render time through
        ``context_timestamp`` — this module's own footer in
        ``external_layout_standard_esy`` (views/report_layout.xml)
        does, and so does core's ``web.internal_layout``. That name
        is injected ONLY by ``ir.actions.report._render_template``,
        i.e. when a report action renders a real PDF/HTML download.
        Other legitimate paths render through
        ``ir.ui.view._render_template`` directly — the document
        layout wizard's live preview
        (``base.document.layout._compute_preview``) is one — and
        every such render died with ``KeyError: 'context_timestamp'``
        (owner report 2026-11-30: the generic error dialog while
        printing/sending an invoice, a flow that opens that wizard;
        the PDF itself was never broken).

        Mirror core's own injection here (same lambda, same user
        timezone), but ONLY when the caller did not provide the
        value, so report-action renders keep core's value untouched
        and every other render path gains the one it was missing.
        """
        values = dict(values or {})
        if "context_timestamp" not in values:
            user = self.env["res.users"].browse(self.env.uid)
            values["context_timestamp"] = lambda t: fields.Datetime.context_timestamp(
                self.with_context(tz=user.tz), t
            )
        return super()._render_template(template, values)

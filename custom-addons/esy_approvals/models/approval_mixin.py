# -*- coding: utf-8 -*-
"""Approval gate mixin for business documents.

A document model opts in by inheriting this mixin and setting
``_esy_approval_scope``. The document then carries an approval state
and two operations:

- ``action_request_approval()`` — build (and submit) an approval
  request from the category governing the document's scope;
- ``_esy_check_approval()`` — called by the document's own confirm /
  post override; raises while a required approval is not granted.

The decision flows back through ``_esy_on_approval_decided`` which
the request calls when it is approved / rejected / cancelled.
"""
from odoo import fields, models, _
from odoo.exceptions import UserError


class EsyApprovalMixin(models.AbstractModel):
    _name = "esy.approval.mixin"
    _description = "ESY Approval Gate Mixin"

    _esy_approval_scope = False

    approval_request_id = fields.Many2one(
        "esy.approval.request",
        string="Approval Request",
        copy=False,
        readonly=True,
        ondelete="set null",
    )
    approval_state = fields.Selection(
        [
            ("none", "Not Requested"),
            ("pending", "Pending Approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        default="none",
        copy=False,
        readonly=True,
    )

    # ------------------------------------------------------------------
    # Per-document hooks (override in each gated model)
    # ------------------------------------------------------------------
    def _esy_approval_amount(self):
        return 0.0

    def _esy_approval_company(self):
        return self.company_id if "company_id" in self._fields else self.env.company

    def _esy_find_category(self):
        return self.env["esy.approval.category"]._find_for(
            self._esy_approval_scope,
            self._esy_approval_company(),
            self._esy_approval_amount(),
        )

    def _esy_needs_approval(self):
        """Whether this document must be approved before proceeding."""
        self.ensure_one()
        return bool(self._esy_find_category())

    # ------------------------------------------------------------------
    # Gate
    # ------------------------------------------------------------------
    def _esy_check_approval(self):
        self.ensure_one()
        if self.approval_state == "approved":
            return
        if not self._esy_needs_approval():
            return
        if self.approval_state == "rejected":
            raise UserError(
                _(
                    "The approval for this document was rejected (%s). "
                    "Request approval again before proceeding.",
                    self.approval_request_id.rejection_reason or _("no reason given"),
                )
            )
        raise UserError(
            _(
                "This document needs approval before it can be confirmed. "
                "Use the “Request Approval” button first."
            )
        )

    def action_request_approval(self):
        for document in self:
            category = document._esy_find_category()
            if not category:
                raise UserError(
                    _(
                        "No approval category is configured for this kind "
                        "of document."
                    )
                )
            request = self.env["esy.approval.request"].create(
                {
                    "category_id": category.id,
                    "company_id": document._esy_approval_company().id,
                    "partner_id": document.partner_id.id
                    if "partner_id" in document._fields and document.partner_id
                    else False,
                    "amount": document._esy_approval_amount(),
                    "currency_id": document.currency_id.id
                    if "currency_id" in document._fields and document.currency_id
                    else document._esy_approval_company().currency_id.id,
                    "res_model": document._name,
                    "res_id": document.id,
                    "document_name": document.display_name,
                }
            )
            document.write(
                {"approval_request_id": request.id, "approval_state": "pending"}
            )
            request.action_submit()
        return True

    def _esy_on_approval_decided(self, request):
        """Called by the request when it reaches a final state."""
        for document in self:
            if document.approval_request_id != request:
                continue
            if request.state == "approved":
                document.write({"approval_state": "approved"})
            elif request.state in ("rejected", "cancelled"):
                document.write({"approval_state": "rejected"})

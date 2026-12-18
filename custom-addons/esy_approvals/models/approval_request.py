# -*- coding: utf-8 -*-
"""Approval requests: one document's run through a category chain."""
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class EsyApprovalRequest(models.Model):
    _name = "esy.approval.request"
    _description = "ESY Approval Request"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "create_date desc, id desc"

    name = fields.Char(
        default="/", copy=False, readonly=True, required=True, index=True
    )
    category_id = fields.Many2one(
        "esy.approval.category", required=True, ondelete="restrict", index=True
    )
    scope = fields.Selection(
        related="category_id.scope", store=True, readonly=True, index=True
    )
    company_id = fields.Many2one(
        "res.company", default=lambda self: self.env.company, index=True
    )
    requester_id = fields.Many2one(
        "res.users",
        string="Requester",
        default=lambda self: self.env.user,
        required=True,
        index=True,
    )
    partner_id = fields.Many2one("res.partner", string="Partner")
    amount = fields.Monetary(default=0.0, currency_field="currency_id")
    currency_id = fields.Many2one(
        "res.currency", default=lambda self: self.env.company.currency_id
    )
    # Link to the gated document (any model).
    res_model = fields.Char(string="Document Model", index=True)
    res_id = fields.Integer(string="Document ID", index=True)
    document_name = fields.Char(string="Document")
    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("pending", "Pending Approval"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
            ("cancelled", "Cancelled"),
        ],
        default="draft",
        required=True,
        tracking=True,
        index=True,
    )
    line_ids = fields.One2many(
        "esy.approval.request.line", "request_id", string="Approver Chain"
    )
    current_line_id = fields.Many2one(
        "esy.approval.request.line",
        string="Current Step",
        compute="_compute_current_line",
        store=True,
    )
    can_approve = fields.Boolean(
        string="Current User Can Decide",
        compute="_compute_can_approve",
        search="_search_can_approve",
    )
    rejection_reason = fields.Text(readonly=True)
    date_decision = fields.Datetime(readonly=True)
    notes = fields.Text()

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "/") == "/":
                vals["name"] = self.env["ir.sequence"].next_by_code(
                    "esy.approval.request"
                ) or "/"
        return super().create(vals_list)

    @api.depends("line_ids.state", "state")
    def _compute_current_line(self):
        for request in self:
            pending = request.line_ids.filtered(lambda l: l.state == "pending")
            request.current_line_id = pending[:1] if pending else False

    @api.depends("current_line_id", "state")
    def _compute_can_approve(self):
        for request in self:
            request.can_approve = bool(
                request.state == "pending"
                and request.current_line_id
                and request.current_line_id._user_can_decide(self.env.user)
            )

    def _search_can_approve(self, operator, value):
        """Search the per-user flag through the stored current step:
        a request waits for the current user when its current line is
        assigned to them or to one of their groups."""
        if operator not in ("=", "!=") or not isinstance(value, bool):
            raise UserError(_("Unsupported search on “Can Decide”."))
        user = self.env.user
        if user.has_group("base.group_system"):
            domain = [("state", "=", "pending")]
        else:
            domain = [
                ("state", "=", "pending"),
                "|",
                ("current_line_id.user_id", "=", user.id),
                ("current_line_id.group_id", "in", user.all_group_ids.ids),
            ]
        if (operator == "=") == bool(value):
            return domain
        return [("id", "not in", self.search(domain).ids)]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------
    def action_submit(self):
        for request in self:
            if request.state not in ("draft", "rejected"):
                raise UserError(_("This request has already been submitted."))
            request.line_ids.unlink()
            steps = request.category_id.step_ids.filtered(
                lambda s: request.amount >= (s.min_amount or 0.0)
            )
            self.env["esy.approval.request.line"].create(
                [
                    {
                        "request_id": request.id,
                        "step_id": step.id,
                        "sequence": step.sequence,
                        "name": step.name,
                        "approver_type": step.approver_type,
                        "user_id": step.user_id.id,
                        "group_id": step.group_id.id,
                    }
                    for step in steps
                ]
            )
            if not steps:
                # The amount is below every tier: nothing to climb.
                request.write(
                    {
                        "state": "approved",
                        "date_decision": fields.Datetime.now(),
                    }
                )
                request.message_post(
                    body=_(
                        "Automatically approved: the amount is below the "
                        "lowest approval tier of this category."
                    )
                )
            else:
                request.write({"state": "pending", "rejection_reason": False})
                request._notify_current_approver()
            request._notify_document()
        return True

    def action_approve(self):
        for request in self:
            line = request.current_line_id
            if request.state != "pending" or not line:
                raise UserError(_("There is no pending step to approve."))
            if not line._user_can_decide(self.env.user):
                raise AccessError(
                    _("You are not the approver of the current step.")
                )
            line.write(
                {
                    "state": "approved",
                    "decided_by_id": self.env.user.id,
                    "decided_at": fields.Datetime.now(),
                }
            )
            request.message_post(
                body=_("Approved at step “%s” by %s.")
                % (line.name, self.env.user.name)
            )
            request.activity_unlink(["mail.mail_activity_data_todo"])
            remaining = request.line_ids.filtered(
                lambda l: l.state == "pending"
            )
            if remaining:
                request._notify_current_approver()
            else:
                request.write(
                    {
                        "state": "approved",
                        "date_decision": fields.Datetime.now(),
                    }
                )
                request._notify_document()
        return True

    def action_open_reject_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Reject Approval Request"),
            "res_model": "esy.approval.reject.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_request_id": self.id},
        }

    def _do_reject(self, reason):
        self.ensure_one()
        line = self.current_line_id
        if self.state != "pending" or not line:
            raise UserError(_("There is no pending step to reject."))
        if not line._user_can_decide(self.env.user):
            raise AccessError(_("You are not the approver of the current step."))
        line.write(
            {
                "state": "rejected",
                "decided_by_id": self.env.user.id,
                "decided_at": fields.Datetime.now(),
                "comment": reason,
            }
        )
        self.write(
            {
                "state": "rejected",
                "rejection_reason": reason,
                "date_decision": fields.Datetime.now(),
            }
        )
        self.message_post(
            body=_("Rejected at step “%s” by %s. Reason: %s")
            % (line.name, self.env.user.name, reason)
        )
        self.activity_unlink(["mail.mail_activity_data_todo"])
        self._notify_document()
        return True

    def action_cancel(self):
        for request in self:
            if request.state in ("approved", "rejected"):
                raise UserError(_("A decided request cannot be cancelled."))
            request.write({"state": "cancelled"})
            request.activity_unlink(["mail.mail_activity_data_todo"])
            request._notify_document()
        return True

    # ------------------------------------------------------------------
    # Notifications + document gate sync
    # ------------------------------------------------------------------
    def _notify_current_approver(self):
        self.ensure_one()
        line = self.current_line_id
        if not line:
            return
        if line.user_id:
            self.activity_schedule(
                "mail.mail_activity_data_todo",
                user_id=line.user_id.id,
                summary=_("Approval requested: %s", self.document_name or self.name),
                note=_(
                    "Amount: %s. Please approve or reject from the "
                    "approval request.",
                    self.amount,
                ),
            )
        elif line.group_id:
            partners = line.group_id.all_user_ids.mapped("partner_id")
            if partners:
                self.message_post(
                    body=_(
                        "Approval requested at step “%s” — any member of "
                        "the group %s can decide.",
                        line.name,
                        line.group_id.name,
                    ),
                    partner_ids=partners.ids,
                )

    def _notify_document(self):
        """Push the decision back to the gated document, if it uses
        the approval mixin."""
        self.ensure_one()
        if not self.res_model or not self.res_id:
            return
        if self.res_model not in self.env:
            return
        # sudo: the deciding approver is not required to hold read/write
        # rights on the gated document itself; syncing its approval
        # state is a system action.
        document = self.env[self.res_model].sudo().browse(self.res_id).exists()
        if document and hasattr(document, "_esy_on_approval_decided"):
            document._esy_on_approval_decided(self)


class EsyApprovalRequestLine(models.Model):
    _name = "esy.approval.request.line"
    _description = "ESY Approval Request Step"
    _order = "request_id, sequence, id"

    request_id = fields.Many2one(
        "esy.approval.request", required=True, ondelete="cascade", index=True
    )
    step_id = fields.Many2one(
        "esy.approval.category.step", ondelete="set null"
    )
    sequence = fields.Integer(default=10)
    name = fields.Char(required=True)
    approver_type = fields.Selection(
        [("user", "Specific User"), ("group", "Group")],
        required=True,
        default="user",
    )
    user_id = fields.Many2one("res.users", string="Approver")
    group_id = fields.Many2one("res.groups", string="Approver Group")
    state = fields.Selection(
        [
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("rejected", "Rejected"),
        ],
        default="pending",
        required=True,
        index=True,
    )
    decided_by_id = fields.Many2one("res.users", string="Decided By")
    decided_at = fields.Datetime()
    comment = fields.Text()

    def _user_can_decide(self, user):
        self.ensure_one()
        if user.has_group("base.group_system"):
            return True
        if self.approver_type == "user":
            return self.user_id == user
        return bool(self.group_id and user in self.group_id.all_user_ids)

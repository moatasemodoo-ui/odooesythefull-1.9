# -*- coding: utf-8 -*-
"""Audit log entries. Written only by the audit hook (sudo), read-only
for administrators in the UI."""
from odoo import fields, models


class EsyAuditLog(models.Model):
    _name = "esy.audit.log"
    _description = "ESY Audit Log Entry"
    _order = "create_date desc, id desc"

    rule_id = fields.Many2one(
        "esy.audit.rule", string="Rule", ondelete="set null", index=True
    )
    model_name = fields.Char(string="Model", required=True, index=True)
    res_id = fields.Integer(string="Record ID", index=True)
    res_name = fields.Char(string="Record")
    user_id = fields.Many2one(
        "res.users", string="User", ondelete="set null", index=True
    )
    action = fields.Selection(
        [
            ("create", "Created"),
            ("write", "Changed"),
            ("unlink", "Deleted"),
        ],
        required=True,
        index=True,
    )
    changes = fields.Text(string="Changes")

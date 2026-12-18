# -*- coding: utf-8 -*-
"""Audit rules: which models (and optionally which fields) are logged.

The heavy lifting lives in :mod:`audit_hook`; this model only stores
the administrator's configuration and invalidates the hook's
per-registry rule cache whenever a rule changes.
"""
from odoo import api, fields, models


class EsyAuditRule(models.Model):
    _name = "esy.audit.rule"
    _description = "ESY Audit Rule"
    _order = "model_name, id"

    name = fields.Char(required=True)
    model_id = fields.Many2one(
        "ir.model",
        string="Model",
        required=True,
        ondelete="cascade",
        domain=[("transient", "=", False)],
    )
    model_name = fields.Char(
        string="Model Technical Name",
        related="model_id.model",
        store=True,
        readonly=True,
        index=True,
    )
    field_ids = fields.Many2many(
        "ir.model.fields",
        "esy_audit_rule_field_rel",
        "rule_id",
        "field_id",
        string="Tracked Fields",
        domain="[('model_id', '=', model_id), ('store', '=', True), "
        "('ttype', 'not in', ['binary', 'one2many'])]",
        help="Leave empty to track every stored field of the model.",
    )
    track_create = fields.Boolean(string="Log Creation", default=True)
    track_write = fields.Boolean(string="Log Changes", default=True)
    track_unlink = fields.Boolean(string="Log Deletion", default=True)
    active = fields.Boolean(default=True)

    _model_unique = models.Constraint(
        "unique(model_id)",
        "There is already an audit rule for this model.",
    )

    # ------------------------------------------------------------------
    # Cache invalidation: the hook caches rules per registry; any rule
    # change must drop the cache so the new configuration applies to
    # the very next write, in every worker using this registry.
    # ------------------------------------------------------------------
    def _invalidate_hook_cache(self):
        from .audit_hook import invalidate_rules_cache

        invalidate_rules_cache(self.env.registry)

    @api.model_create_multi
    def create(self, vals_list):
        rules = super().create(vals_list)
        self._invalidate_hook_cache()
        return rules

    def write(self, vals):
        result = super().write(vals)
        self._invalidate_hook_cache()
        return result

    def unlink(self):
        result = super().unlink()
        self._invalidate_hook_cache()
        return result

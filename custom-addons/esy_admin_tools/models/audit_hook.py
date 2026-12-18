# -*- coding: utf-8 -*-
"""Audit hook: thin wrappers around ``BaseModel.create/write/unlink``.

Design constraints (this code runs on EVERY write in the system):

- **Cheap by default.** When no rule covers the model being written,
  the wrappers do one attribute read + one dict lookup and delegate.
  Rules are cached per registry (i.e. per database) and invalidated
  by the rule model on every rule change.
- **Never break business writes.** Every audit side effect runs in a
  try/except; log rows are written inside a savepoint, and the rule's
  existence is re-checked against the database before logging, so a
  stale cache entry (e.g. a rule created inside a rolled-back test
  transaction) can never poison a later, unrelated transaction with
  a foreign-key error.
- **No self-logging.** The audit models themselves and transient
  models are never logged.

Value summaries are human-readable: relational fields are rendered
by display name, long text is truncated, binary content is never
copied into the log.
"""
import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

_CACHE_ATTR = "_esy_audit_rules_cache"
_EXCLUDED_MODELS = frozenset(
    {"esy.audit.log", "esy.audit.rule", "ir.rule", "ir.model.access"}
)
# Fields never worth an audit line even when a rule tracks "all fields".
_NOISE_FIELDS = frozenset(
    {
        "create_date",
        "create_uid",
        "write_date",
        "write_uid",
        "__last_update",
        "display_name",
        "message_last_post",
        "activity_date_deadline",
    }
)
_MAX_VALUE_LEN = 120


def invalidate_rules_cache(registry):
    if hasattr(registry, _CACHE_ATTR):
        delattr(registry, _CACHE_ATTR)


def _load_rules(env):
    """Return {model_name: rule-info} for all active rules."""
    rules = {}
    try:
        records = (
            env["esy.audit.rule"]
            .sudo()
            .search([("active", "=", True)])
        )
        for rule in records:
            rules[rule.model_id.model] = {
                "rule_id": rule.id,
                "create": bool(rule.track_create),
                "write": bool(rule.track_write),
                "unlink": bool(rule.track_unlink),
                "fields": set(rule.field_ids.mapped("name")),
            }
    except Exception:  # noqa: BLE001 - table may not exist mid-install
        _logger.debug("ESY audit: rules not loadable yet", exc_info=True)
        return {}
    return rules


def _rule_for(env, model_name):
    if model_name in _EXCLUDED_MODELS or model_name.startswith("esy.audit."):
        return None
    registry = env.registry
    cache = getattr(registry, _CACHE_ATTR, None)
    if cache is None:
        cache = _load_rules(env)
        setattr(registry, _CACHE_ATTR, cache)
    return cache.get(model_name)


def _format_value(record, field_name, value):
    """Render one field value for the change summary."""
    field = record._fields.get(field_name)
    if field is None:
        return str(value)
    if field.type == "many2one":
        if not value:
            return "-"
        target = record[field_name]
        return target.display_name if target else str(value)
    if field.type in ("many2many", "one2many"):
        if not value:
            return "-"
        targets = record[field_name]
        names = targets.mapped("display_name")
        return ", ".join(names[:5]) + ("…" if len(names) > 5 else "")
    if field.type == "binary":
        return "(binary content)"
    if value is False or value is None:
        return "-"
    text = str(value)
    if len(text) > _MAX_VALUE_LEN:
        text = text[:_MAX_VALUE_LEN] + "…"
    return text


def _write_logs(env, entries):
    """Persist log rows inside a savepoint; never raise."""
    if not entries:
        return
    try:
        # Re-verify the rule still exists: a cached rule may come from
        # a transaction that was rolled back (test isolation), and a
        # dangling rule_id would abort the caller's transaction.
        rule_ids = {entry["rule_id"] for entry in entries}
        existing = set(
            env["esy.audit.rule"].sudo().browse(list(rule_ids)).exists().ids
        )
        entries = [e for e in entries if e["rule_id"] in existing]
        if not entries:
            invalidate_rules_cache(env.registry)
            return
        with env.cr.savepoint():
            env["esy.audit.log"].sudo().create(entries)
    except Exception:  # noqa: BLE001 - auditing must never break writes
        _logger.exception("ESY audit: failed to write audit log entries")


def _base_entry(env, info, model_name, record, action, changes):
    return {
        "rule_id": info["rule_id"],
        "model_name": model_name,
        "res_id": record.id,
        "res_name": (record.display_name or "")[:255],
        "user_id": env.user.id,
        "action": action,
        "changes": changes,
    }


# ----------------------------------------------------------------------
# create
# ----------------------------------------------------------------------
_ORIGINAL_CREATE = models.BaseModel.create


@api.model_create_multi
def _esy_create(self, vals_list):
    records = _ORIGINAL_CREATE(self, vals_list)
    try:
        if not self._transient:
            info = _rule_for(self.env, self._name)
            if info and info["create"] and records:
                entries = []
                for record, vals in zip(records, vals_list):
                    tracked = [
                        fname
                        for fname in vals
                        if fname not in _NOISE_FIELDS
                        and (not info["fields"] or fname in info["fields"])
                        and fname in self._fields
                        and self._fields[fname].store
                    ]
                    summary = "; ".join(
                        "%s = %s"
                        % (fname, _format_value(record, fname, vals[fname]))
                        for fname in tracked[:20]
                    )
                    entries.append(
                        _base_entry(
                            self.env, info, self._name, record, "create", summary
                        )
                    )
                _write_logs(self.env, entries)
    except Exception:  # noqa: BLE001
        _logger.exception("ESY audit: create hook failed for %s", self._name)
    return records


# ----------------------------------------------------------------------
# write
# ----------------------------------------------------------------------
_ORIGINAL_WRITE = models.BaseModel.write


def _esy_write(self, vals):
    info = None
    tracked_fields = []
    old_values = {}
    try:
        if not self._transient and self:
            info = _rule_for(self.env, self._name)
            if info and info["write"]:
                candidates = [
                    fname
                    for fname in vals
                    if fname not in _NOISE_FIELDS
                    and fname in self._fields
                    and self._fields[fname].store
                    and self._fields[fname].type != "binary"
                ]
                if info["fields"]:
                    candidates = [f for f in candidates if f in info["fields"]]
                tracked_fields = candidates
                for record in self:
                    old_values[record.id] = {
                        fname: record[fname] for fname in tracked_fields
                    }
    except Exception:  # noqa: BLE001
        _logger.exception("ESY audit: write hook pre-capture failed")
        info = None
    result = _ORIGINAL_WRITE(self, vals)
    if info and tracked_fields and old_values:
        try:
            entries = []
            for record in self:
                parts = []
                for fname in tracked_fields:
                    old = old_values.get(record.id, {}).get(fname)
                    new = record[fname]
                    if old != new:
                        parts.append(
                            "%s: %s → %s"
                            % (
                                fname,
                                _format_value(record, fname, old),
                                _format_value(record, fname, new),
                            )
                        )
                if parts:
                    entries.append(
                        _base_entry(
                            self.env,
                            info,
                            self._name,
                            record,
                            "write",
                            "; ".join(parts[:20]),
                        )
                    )
            _write_logs(self.env, entries)
        except Exception:  # noqa: BLE001
            _logger.exception("ESY audit: write hook failed for %s", self._name)
    return result


# ----------------------------------------------------------------------
# unlink
# ----------------------------------------------------------------------
_ORIGINAL_UNLINK = models.BaseModel.unlink


def _esy_unlink(self):
    info = None
    snapshots = []
    try:
        if not self._transient and self:
            info = _rule_for(self.env, self._name)
            if info and info["unlink"]:
                snapshots = [
                    (record.id, (record.display_name or "")[:255])
                    for record in self
                ]
    except Exception:  # noqa: BLE001
        _logger.exception("ESY audit: unlink hook pre-capture failed")
        info = None
    result = _ORIGINAL_UNLINK(self)
    if info and snapshots:
        entries = [
            {
                "rule_id": info["rule_id"],
                "model_name": self._name,
                "res_id": res_id,
                "res_name": res_name,
                "user_id": self.env.user.id,
                "action": "unlink",
                "changes": "",
            }
            for res_id, res_name in snapshots
        ]
        _write_logs(self.env, entries)
    return result


models.BaseModel.create = _esy_create
models.BaseModel.write = _esy_write
models.BaseModel.unlink = _esy_unlink

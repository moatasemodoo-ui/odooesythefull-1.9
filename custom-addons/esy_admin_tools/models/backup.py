# -*- coding: utf-8 -*-
"""Automated database backups.

Each run dumps the *current* database (plus its filestore) through
Odoo's own :func:`odoo.service.db.dump_db` — the same mechanism the
database manager uses — into a local directory, records the outcome
and prunes older backups beyond the retention count.

Configuration lives in ``ir.config_parameter``:

- ``esy_admin_tools.backup_dir`` — target directory
  (default: ``<data_dir>/esy_backups``);
- ``esy_admin_tools.backup_retention`` — how many successful backups
  to keep (default: 7).
"""
import logging
import os
from datetime import datetime

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.service import db as db_service
from odoo.tools import config as odoo_config

_logger = logging.getLogger(__name__)

PARAM_DIR = "esy_admin_tools.backup_dir"
PARAM_RETENTION = "esy_admin_tools.backup_retention"
DEFAULT_RETENTION = 7


class EsyBackup(models.Model):
    _name = "esy.backup"
    _description = "ESY Database Backup"
    _order = "create_date desc, id desc"

    name = fields.Char(string="File Name", readonly=True)
    db_name = fields.Char(string="Database", readonly=True, index=True)
    file_path = fields.Char(string="File Path", readonly=True)
    size_bytes = fields.Integer(string="Size (bytes)", readonly=True)
    size_display = fields.Char(
        string="Size", compute="_compute_size_display", readonly=True
    )
    state = fields.Selection(
        [("done", "Done"), ("failed", "Failed")], readonly=True, index=True
    )
    log = fields.Text(readonly=True)
    origin = fields.Selection(
        [("cron", "Scheduled"), ("manual", "Manual")],
        default="manual",
        readonly=True,
    )

    @api.depends("size_bytes")
    def _compute_size_display(self):
        for backup in self:
            size = backup.size_bytes or 0
            for unit in ("B", "KB", "MB", "GB"):
                if size < 1024 or unit == "GB":
                    backup.size_display = "%.1f %s" % (size, unit)
                    break
                size /= 1024.0

    # ------------------------------------------------------------------
    # Configuration helpers
    # ------------------------------------------------------------------
    @api.model
    def _backup_dir(self):
        configured = (
            self.env["ir.config_parameter"].sudo().get_param(PARAM_DIR)
        )
        if configured:
            return configured
        return os.path.join(odoo_config["data_dir"], "esy_backups")

    @api.model
    def _retention(self):
        raw = self.env["ir.config_parameter"].sudo().get_param(PARAM_RETENTION)
        try:
            return max(1, int(raw))
        except (TypeError, ValueError):
            return DEFAULT_RETENTION

    # ------------------------------------------------------------------
    # Backup execution
    # ------------------------------------------------------------------
    @api.model
    def action_backup_now(self, origin="manual"):
        """Run one backup of the current database; return its record.

        Failures are recorded (state ``failed`` + log) instead of
        raised, so a broken scheduled run never kills the cron; the
        manual wizard re-raises for immediate feedback.
        """
        db_name = self.env.cr.dbname
        backup_dir = self._backup_dir()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = "%s_%s.zip" % (db_name, timestamp)
        file_path = os.path.join(backup_dir, filename)
        try:
            os.makedirs(backup_dir, exist_ok=True)
            with open(file_path, "wb") as stream:
                db_service.dump_db(db_name, stream, backup_format="zip")
            size = os.path.getsize(file_path)
            if not size:
                raise UserError(_("The backup file is empty."))
            record = self.create(
                {
                    "name": filename,
                    "db_name": db_name,
                    "file_path": file_path,
                    "size_bytes": size,
                    "state": "done",
                    "origin": origin,
                    "log": "Backup written to %s" % file_path,
                }
            )
            self._prune_old_backups()
            return record
        except Exception as exc:  # noqa: BLE001 - record, don't crash cron
            _logger.exception("ESY backup failed for database %s", db_name)
            try:
                if os.path.exists(file_path):
                    os.unlink(file_path)
            except OSError:
                pass
            return self.create(
                {
                    "name": filename,
                    "db_name": db_name,
                    "file_path": file_path,
                    "size_bytes": 0,
                    "state": "failed",
                    "origin": origin,
                    "log": str(exc),
                }
            )

    @api.model
    def _prune_old_backups(self):
        retention = self._retention()
        done = self.search(
            [("state", "=", "done"), ("db_name", "=", self.env.cr.dbname)],
            order="create_date desc, id desc",
        )
        for backup in done[retention:]:
            try:
                if backup.file_path and os.path.exists(backup.file_path):
                    os.unlink(backup.file_path)
            except OSError:
                _logger.warning(
                    "ESY backup: could not delete old file %s", backup.file_path
                )
            backup.unlink()

    @api.model
    def cron_backup(self):
        """Scheduled action entry point (daily by default)."""
        self.action_backup_now(origin="cron")
        return True

    def action_download(self):
        """Open the backup file through a binary download action."""
        self.ensure_one()
        if self.state != "done" or not self.file_path or not os.path.exists(
            self.file_path
        ):
            raise UserError(_("This backup file is no longer available."))
        import base64

        with open(self.file_path, "rb") as stream:
            content = base64.b64encode(stream.read())
        attachment = self.env["ir.attachment"].sudo().create(
            {
                "name": self.name,
                "datas": content,
                "mimetype": "application/zip",
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }

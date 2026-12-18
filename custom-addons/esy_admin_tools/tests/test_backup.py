# -*- coding: utf-8 -*-
import os
import tempfile

from odoo.tests.common import TransactionCase


class TestBackup(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Backup = cls.env["esy.backup"]
        cls.backup_dir = tempfile.mkdtemp(prefix="esy_backup_test_")
        cls.env["ir.config_parameter"].sudo().set_param(
            "esy_admin_tools.backup_dir", cls.backup_dir
        )

    def test_backup_now_produces_record_and_file(self):
        record = self.Backup.action_backup_now()
        self.assertEqual(record.state, "done")
        self.assertEqual(record.db_name, self.env.cr.dbname)
        self.assertTrue(record.file_path)
        self.assertTrue(
            os.path.exists(record.file_path), "backup file must exist on disk"
        )
        self.assertGreater(record.size_bytes, 0)
        self.assertEqual(os.path.getsize(record.file_path), record.size_bytes)

    def test_prune_keeps_only_retention_count(self):
        self.env["ir.config_parameter"].sudo().set_param(
            "esy_admin_tools.backup_retention", "1"
        )
        first = self.Backup.action_backup_now()
        self.assertEqual(first.state, "done")
        first_path = first.file_path
        second = self.Backup.action_backup_now()
        self.assertEqual(second.state, "done")
        remaining = self.Backup.search(
            [("state", "=", "done"), ("db_name", "=", self.env.cr.dbname)]
        )
        self.assertEqual(len(remaining), 1)
        self.assertEqual(remaining, second)
        self.assertFalse(first.exists(), "pruned backup record must be deleted")
        self.assertFalse(
            os.path.exists(first_path),
            "pruned backup file must be deleted from disk",
        )

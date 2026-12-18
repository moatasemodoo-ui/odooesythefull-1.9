# -*- coding: utf-8 -*-
import base64

from odoo.tests.common import TransactionCase, tagged


# post_install: the isolation test creates a second company, whose
# partner insert needs account's res.partner fields (autopost_bills
# NOT NULL column) to be registered — only guaranteed once every
# module is loaded.
@tagged('post_install', '-at_install')
class TestEsyDocuments(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Folder = cls.env['esy.document.folder']
        cls.Tag = cls.env['esy.document.tag']
        cls.Document = cls.env['esy.document']
        cls.company_b = cls.env['res.company'].create({'name': 'شركة ب'})
        cls.user_b = cls.env['res.users'].create({
            'name': 'مستخدم الشركة ب',
            'login': 'doc_user_b',
            'company_id': cls.company_b.id,
            'company_ids': [(6, 0, [cls.company_b.id])],
            'group_ids': [(4, cls.env.ref(
                'esy_documents.group_esy_document_user').id)],
        })
        cls.user_a = cls.env['res.users'].create({
            'name': 'مستخدم الشركة أ',
            'login': 'doc_user_a',
            'company_id': cls.env.company.id,
            'company_ids': [(6, 0, [cls.env.company.id])],
            'group_ids': [(4, cls.env.ref(
                'esy_documents.group_esy_document_user').id)],
        })
        cls.parent = cls.Folder.create({'name': 'العقود'})
        cls.child = cls.Folder.create({
            'name': 'عقود ٢٠٢٦', 'parent_id': cls.parent.id})
        cls.tag = cls.Tag.create({'name': 'مهم', 'color': 1})

    def test_folder_hierarchy(self):
        self.assertEqual(self.child.complete_name, 'العقود / عقود ٢٠٢٦')
        self.assertEqual(self.parent.child_ids, self.child)

    def test_folder_name_create(self):
        # Regression: inline quick-create from a many2one goes through
        # name_create(), whose default implementation writes the typed
        # text into _rec_name — here complete_name, a computed field —
        # leaving the required `name` NULL (not-null violation in
        # production). The override must create through `name`.
        folder_id, display_name = self.Folder.name_create('مجلد سريع')
        folder = self.Folder.browse(folder_id)
        self.assertTrue(folder.exists())
        self.assertEqual(folder.name, 'مجلد سريع')
        self.assertEqual(folder.complete_name, 'مجلد سريع')
        self.assertEqual(display_name, 'مجلد سريع')

    def test_folder_nested_complete_name(self):
        nested = self.Folder.create({
            'name': 'فرعي', 'parent_id': self.parent.id})
        self.assertEqual(nested.name, 'فرعي')
        self.assertEqual(nested.complete_name, 'العقود / فرعي')

    def test_document_with_attachment(self):
        content = base64.b64encode('محتوى ملف تجريبي'.encode('utf-8'))
        doc = self.Document.create({
            'name': 'عقد تجريبي',
            'folder_id': self.child.id,
            'tag_ids': [(4, self.tag.id)],
            'datas': content,
            'file_name': 'contract.txt',
        })
        attachment = doc._get_attachment()
        self.assertTrue(attachment, 'the file must be stored as attachment')
        self.assertEqual(attachment.datas, content)
        self.assertEqual(doc.owner_id, self.env.user)
        self.assertEqual(self.child.document_count, 1)

    def test_company_isolation(self):
        doc = self.Document.create({'name': 'مستند الشركة أ'})
        found = self.Document.with_user(self.user_b).search(
            [('id', '=', doc.id)])
        self.assertFalse(found, 'company B user must not read company A docs')
        own = self.Document.with_user(self.user_b).with_company(
            self.company_b).create({'name': 'مستند الشركة ب'})
        self.assertEqual(own.company_id, self.company_b)
        # Reverse direction with a plain company-A documents user
        # (the admin running the test suite is a system admin and is
        # intentionally outside the group record rules).
        self.assertFalse(self.Document.with_user(self.user_a).search(
            [('id', '=', own.id)]),
            'company A user must not read company B docs either')

    def test_folder_tag_filters(self):
        self.Document.create({
            'name': 'في المجلد', 'folder_id': self.parent.id,
            'tag_ids': [(4, self.tag.id)]})
        self.Document.create({'name': 'بدون تصنيف'})
        by_folder = self.Document.search(
            [('folder_id', '=', self.parent.id)])
        self.assertEqual(by_folder.mapped('name'), ['في المجلد'])
        by_tag = self.Document.search([('tag_ids', 'in', self.tag.id)])
        self.assertEqual(by_tag.mapped('name'), ['في المجلد'])

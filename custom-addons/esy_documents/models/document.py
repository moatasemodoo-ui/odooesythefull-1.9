# -*- coding: utf-8 -*-
import base64

from odoo import api, fields, models, _
from odoo.exceptions import UserError


class EsyDocumentFolder(models.Model):
    _name = 'esy.document.folder'
    _description = 'مجلد مستندات'
    _parent_name = 'parent_id'
    _parent_store = True
    _order = 'complete_name'
    _rec_name = 'complete_name'

    name = fields.Char(string='اسم المجلد', required=True)
    complete_name = fields.Char(
        string='الاسم الكامل', compute='_compute_complete_name',
        store=True, recursive=True)
    parent_id = fields.Many2one(
        'esy.document.folder', string='المجلد الأب', ondelete='restrict',
        index=True)
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many(
        'esy.document.folder', 'parent_id', string='المجلدات الفرعية')
    company_id = fields.Many2one(
        'res.company', string='الشركة', required=True,
        default=lambda self: self.env.company, index=True)
    document_ids = fields.One2many(
        'esy.document', 'folder_id', string='المستندات')
    document_count = fields.Integer(
        string='عدد المستندات', compute='_compute_document_count')

    @api.model
    def name_create(self, name):
        # _rec_name is complete_name, a computed field: the default
        # name_create() writes the typed text into _rec_name, i.e. into
        # complete_name, and leaves the required `name` empty — a
        # not-null violation on quick-create from a many2one. Create
        # through `name` instead; complete_name is computed from it.
        folder = self.create({'name': name})
        return folder.id, folder.display_name

    @api.depends('name', 'parent_id.complete_name')
    def _compute_complete_name(self):
        for folder in self:
            if folder.parent_id:
                folder.complete_name = '%s / %s' % (
                    folder.parent_id.complete_name, folder.name)
            else:
                folder.complete_name = folder.name

    def _compute_document_count(self):
        counts = self.env['esy.document']._read_group(
            [('folder_id', 'in', self.ids)], ['folder_id'], ['__count'])
        mapped = {folder.id: count for folder, count in counts}
        for folder in self:
            folder.document_count = mapped.get(folder.id, 0)


class EsyDocumentTag(models.Model):
    _name = 'esy.document.tag'
    _description = 'وسم مستند'
    _order = 'name'

    name = fields.Char(string='الوسم', required=True)
    color = fields.Integer(string='اللون', default=0)
    company_id = fields.Many2one(
        'res.company', string='الشركة',
        default=lambda self: self.env.company, index=True)


class EsyDocument(models.Model):
    _name = 'esy.document'
    _description = 'مستند'
    _order = 'create_date desc'

    name = fields.Char(string='اسم المستند', required=True)
    folder_id = fields.Many2one(
        'esy.document.folder', string='المجلد', ondelete='set null',
        index=True)
    tag_ids = fields.Many2many(
        'esy.document.tag', 'esy_document_tag_rel', 'document_id',
        'tag_id', string='الوسوم')
    datas = fields.Binary(string='الملف', attachment=True)
    file_name = fields.Char(string='اسم الملف')
    description = fields.Text(string='الوصف')
    owner_id = fields.Many2one(
        'res.users', string='المالك', required=True,
        default=lambda self: self.env.user, index=True)
    company_id = fields.Many2one(
        'res.company', string='الشركة', required=True,
        default=lambda self: self.env.company, index=True)
    # Optional link to any record of the system (invoice, sale order...).
    res_model = fields.Char(string='نموذج السجل المرتبط')
    res_id = fields.Integer(string='معرّف السجل المرتبط')
    related_record = fields.Char(
        string='السجل المرتبط', compute='_compute_related_record')
    attachment_id = fields.Many2one(
        'ir.attachment', string='المرفق', compute='_compute_attachment_info')
    mimetype = fields.Char(
        string='نوع الملف', compute='_compute_attachment_info')
    file_size = fields.Integer(
        string='الحجم (بايت)', compute='_compute_attachment_info')
    preview_image = fields.Image(
        string='معاينة', compute='_compute_preview_image', max_width=512,
        max_height=512)

    @api.depends('res_model', 'res_id')
    def _compute_related_record(self):
        for doc in self:
            label = False
            if doc.res_model and doc.res_id and doc.res_model in self.env:
                record = self.env[doc.res_model].browse(doc.res_id)
                if record.exists():
                    label = record.display_name
            doc.related_record = label

    def _get_attachment(self):
        self.ensure_one()
        return self.env['ir.attachment'].search([
            ('res_model', '=', self._name),
            ('res_id', '=', self.id),
            ('res_field', '=', 'datas'),
        ], limit=1)

    @api.depends('datas')
    def _compute_attachment_info(self):
        for doc in self:
            attachment = doc._get_attachment() if doc.id else False
            doc.attachment_id = attachment
            doc.mimetype = attachment.mimetype if attachment else False
            doc.file_size = attachment.file_size if attachment else 0

    @api.depends('datas', 'mimetype')
    def _compute_preview_image(self):
        for doc in self:
            if doc.datas and doc.mimetype and \
                    doc.mimetype.startswith('image/'):
                doc.preview_image = doc.datas
            else:
                doc.preview_image = False

    @api.onchange('datas', 'file_name')
    def _onchange_datas_name(self):
        if self.file_name and not self.name:
            self.name = self.file_name

    def action_open_related(self):
        self.ensure_one()
        if not self.res_model or not self.res_id:
            raise UserError(_('هذا المستند غير مرتبط بأي سجل.'))
        return {
            'type': 'ir.actions.act_window',
            'res_model': self.res_model,
            'res_id': self.res_id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_download(self):
        self.ensure_one()
        if not self.attachment_id:
            raise UserError(_('لا يوجد ملف مرفق بهذا المستند.'))
        return {
            'type': 'ir.actions.act_url',
            'url': '/web/content/%s?download=true' % self.attachment_id.id,
            'target': 'self',
        }

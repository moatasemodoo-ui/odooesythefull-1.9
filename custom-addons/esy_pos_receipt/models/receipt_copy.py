# -*- coding: utf-8 -*-
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError

# Font stacks offered in the design editor. The value stored on the copy is
# the key; the CSS stack is what the POS receipt and the backend live
# preview apply. Stacks end in a generic family so they always render.
ESY_FONT_STACKS = {
    'sans': "'Segoe UI', Tahoma, Arial, sans-serif",
    'arial': "Arial, Helvetica, sans-serif",
    'tahoma': "Tahoma, Geneva, sans-serif",
    'cairo': "'Cairo', 'Segoe UI', Tahoma, sans-serif",
    'amiri': "'Amiri', 'Traditional Arabic', serif",
    'mono': "'Courier New', Courier, monospace",
}

# Base receipt font size (px) per size choice; headings scale with em.
ESY_FONT_SIZES = {
    'small': 11,
    'normal': 13,
    'large': 16,
}

# Printable width (px at 96 dpi) per paper width.
ESY_PAPER_WIDTHS = {
    '58': 219,
    '80': 302,
}


class EsyPosReceiptCopy(models.Model):
    _name = 'esy.pos.receipt.copy'
    _description = 'POS Receipt Copy'
    _order = 'config_id, sequence, id'

    config_id = fields.Many2one(
        'pos.config', string='Point of Sale', required=True, ondelete='cascade')
    name = fields.Char(string='Copy Name', required=True)
    copy_type = fields.Selection([
        ('customer', 'Customer Invoice'),
        ('section', 'Section Invoice'),
    ], string='Copy Type', required=True, default='customer')
    section_id = fields.Many2one(
        'product.category', string='Section (Product Category)')
    design = fields.Selection([
        ('customer', 'Customer Design'),
        ('section', 'Section Design'),
        ('kitchen', 'Kitchen Design'),
        ('compact', 'Compact Design'),
    ], string='Design', required=True, default='customer')
    copies = fields.Integer(string='Number of Copies', default=1)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)

    # ------------------------------------------------------------------
    # Design editor settings (per copy). Every copy prints with its own
    # design; these fields drive both the POS receipt and the backend
    # live preview.
    # ------------------------------------------------------------------
    template_style = fields.Selection([
        ('classic', 'Classic Table'),
        ('rounded', 'Rounded Frames'),
        ('compact', 'Compact Table'),
        ('modern', 'Modern'),
    ], string='Template', required=True, default='classic',
        help='Overall layout of this copy: classic bordered table, '
             'rounded frames, compact tight table, or a modern clean look.')
    font_family = fields.Selection([
        ('sans', 'Default Sans'),
        ('arial', 'Arial'),
        ('tahoma', 'Tahoma'),
        ('cairo', 'Cairo (Arabic)'),
        ('amiri', 'Amiri (Arabic Serif)'),
        ('mono', 'Monospace'),
    ], string='Font', required=True, default='sans')
    font_size = fields.Selection([
        ('small', 'Small'),
        ('normal', 'Normal'),
        ('large', 'Large'),
    ], string='Font Size', required=True, default='normal')
    header_color = fields.Char(
        string='Header Color', default='#0e7c66',
        help='Color of the copy title and the totals band.')
    text_color = fields.Char(
        string='Text Color', default='#16242e',
        help='Main text color of the receipt.')
    accent_color = fields.Char(
        string='Accent Background', default='#d9efe8',
        help='Background color of the header band and table header.')
    paper_width = fields.Selection([
        ('58', '58 mm'),
        ('80', '80 mm'),
    ], string='Paper Width', required=True, default='80')
    show_logo = fields.Boolean(string='Show Logo', default=True)
    show_tax = fields.Boolean(string='Show Tax Line', default=True)
    show_payments = fields.Boolean(string='Show Payments', default=True)
    header_text = fields.Char(
        string='Header Text',
        help='Extra line printed under the company name, for example a '
             'branch name or a phone number.')
    footer_text = fields.Char(
        string='Footer Text',
        help='Line printed at the bottom of the receipt, for example a '
             'thank-you message.')

    # Anchor field hosting the live-preview widget in the form. It holds
    # no data; the widget reads the design fields above and re-renders a
    # sample receipt whenever they change.
    design_preview = fields.Boolean(
        string='Live Preview', compute='_compute_design_preview')

    def _compute_design_preview(self):
        for rec in self:
            rec.design_preview = True

    @api.onchange('copy_type')
    def _onchange_copy_type(self):
        if self.copy_type == 'customer':
            self.section_id = False
            if self.design in ('section', 'kitchen'):
                self.design = 'customer'
        elif self.copy_type == 'section' and self.design == 'customer':
            self.design = 'section'

    @api.constrains('copy_type', 'section_id')
    def _check_section(self):
        for rec in self:
            if rec.copy_type == 'section' and not rec.section_id:
                raise ValidationError(
                    _('Choose a section (product category) for a section invoice.'))

    @api.constrains('copies')
    def _check_copies(self):
        for rec in self:
            if rec.copies < 1:
                raise ValidationError(
                    _('Number of copies must be at least 1.'))

    def esy_design_settings(self):
        """Resolved design settings for this copy.

        Returns plain CSS-ready values consumed identically by the POS
        receipt (EsyReceiptBatch) and the backend live preview, so what
        the owner sees in the preview is what prints.
        """
        self.ensure_one()
        return {
            'template_style': self.template_style or 'classic',
            'font_family': ESY_FONT_STACKS.get(
                self.font_family, ESY_FONT_STACKS['sans']),
            'font_size': ESY_FONT_SIZES.get(self.font_size, 13),
            'header_color': self.header_color or '#0e7c66',
            'text_color': self.text_color or '#16242e',
            'accent_color': self.accent_color or '#d9efe8',
            'paper_width': self.paper_width or '80',
            'width_px': ESY_PAPER_WIDTHS.get(self.paper_width, 302),
            'show_logo': bool(self.show_logo),
            'show_tax': bool(self.show_tax),
            'show_payments': bool(self.show_payments),
            'header_text': self.header_text or '',
            'footer_text': self.footer_text or '',
        }

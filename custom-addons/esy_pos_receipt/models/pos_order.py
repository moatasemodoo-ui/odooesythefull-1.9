# -*- coding: utf-8 -*-
from odoo import api, fields, models


class PosOrder(models.Model):
    _inherit = 'pos.order'

    @api.model
    def esy_get_receipt_copies(self, order_id):
        """Return the receipt copies to print for a POS order.

        Called by the POS frontend when printing. Each returned copy is a
        dict with the lines (already filtered for section copies), the
        totals, the copy name and the copy's resolved design settings
        (template, font, colors, paper width, header/footer options), so
        every copy prints with its own design. Section copies with no
        matching lines in the order are skipped, so an order with a single
        section never prints an empty section copy.

        Returns [] when the feature is off, no copies are configured, or
        the order does not exist — the caller then falls back to the
        standard single receipt.
        """
        order = self.sudo().browse(order_id)
        if not order or not order.exists():
            return []
        config = order.config_id
        if not config or not config.esy_receipt_enabled:
            return []
        copies = config.esy_receipt_copy_ids.filtered(lambda c: c.active)
        if not copies:
            return []
        company = order.company_id
        logo_url = ('/web/image/res.company/%s/logo' % company.id
                    if company and company.logo else '')
        result = []
        for copy in copies.sorted(key=lambda c: (c.sequence, c.id)):
            base = {
                'name': copy.name,
                'design': copy.design,
                'settings': copy.esy_design_settings(),
                'currency': order.currency_id.symbol or '',
                'order_ref': order.pos_reference or order.name,
                'order_date': fields.Datetime.to_string(order.date_order),
                'config_name': config.name,
                'company': company.name or '',
                'logo_url': logo_url,
            }
            if copy.copy_type == 'section':
                lines = self._esy_receipt_section_lines(order, copy.section_id)
                if not lines:
                    continue
                subtotal = sum(line['subtotal'] for line in lines)
                total = sum(line['subtotal_incl'] for line in lines)
                base.update({
                    'copy_type': 'section',
                    'section_name': copy.section_id.name,
                    'lines': lines,
                    'subtotal': subtotal,
                    'tax': total - subtotal,
                    'total': total,
                    'payments': [],
                    'change': 0.0,
                    'amount_paid': 0.0,
                })
            else:
                lines = self._esy_receipt_all_lines(order)
                subtotal = sum(line['subtotal'] for line in lines)
                base.update({
                    'copy_type': 'customer',
                    'section_name': False,
                    'lines': lines,
                    'subtotal': subtotal,
                    'tax': order.amount_tax,
                    'total': order.amount_total,
                    'payments': [{
                        'name': pay.payment_method_id.name,
                        'amount': pay.amount,
                    } for pay in order.payment_ids],
                    'change': (order.amount_paid - order.amount_total
                               if order.amount_paid else 0.0),
                    'amount_paid': order.amount_paid,
                })
            result.append(base)
            # A copy configured with copies=N is printed N times.
            for _i in range(max(copy.copies, 1) - 1):
                result.append(dict(base))
        return result

    def _esy_receipt_all_lines(self, order):
        return [self._esy_receipt_line_dict(line) for line in order.lines]

    def _esy_receipt_section_lines(self, order, section):
        # The section and all of its descendant categories.
        cats = self.env['product.category'].sudo().search(
            [('id', 'child_of', section.id)])
        cat_ids = set(cats.ids)
        lines = []
        for line in order.lines:
            categ = line.product_id.categ_id
            if categ and categ.id in cat_ids:
                lines.append(self._esy_receipt_line_dict(line))
        return lines

    def _esy_receipt_line_dict(self, line):
        return {
            'product': line.full_product_name or line.product_id.display_name,
            'qty': line.qty,
            'price_unit': line.price_unit,
            'subtotal': line.price_subtotal,
            'subtotal_incl': line.price_subtotal_incl,
            'note': line.customer_note or False,
        }

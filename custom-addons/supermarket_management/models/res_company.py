# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class ResCompany(models.Model):
    _inherit = 'res.company'

    store_profile = fields.Selection(
        [('grocery', 'Grocery (Baqala)'), ('supermarket', 'Supermarket')],
        string='Store Profile', default='supermarket',
        help='Grocery mode shows only the simple supermarket menus '
             '(POS, products, debt book, simple stock, short dashboard) '
             'for the same data. Supermarket mode shows everything.')
    supermarket_default_margin = fields.Float(
        string='Default Sale Margin %', default=20.0,
        help='Default margin used by the price-update wizard when a '
             'product category has no margin of its own.')
    supermarket_aden_factor = fields.Float(
        string='Aden Price Factor', default=3.0,
        help='Aden-zone prices are computed as Sanaa prices multiplied '
             'by this exchange-rate factor.')
    supermarket_credit_enforce = fields.Boolean(
        string='Block Credit Sales Over the Limit', default=False,
        help='When enabled, confirming a customer invoice that would '
             'push the customer over their supermarket credit limit '
             'is blocked. When disabled, the limit stays visible in '
             'the debt book with over-limit highlighting only.')

    def action_apply_store_profile(self):
        """Apply the store profile to supermarket users' menu access.

        Robust Odoo way chosen for v1: advanced supermarket menus are
        restricted to the ``group_supermarket_full`` group (plus system
        administrators). Applying the profile grants that group to all
        supermarket users (Supermarket profile) or revokes it (Grocery
        profile). Same data, no migration — only menu visibility moves.
        """
        self.ensure_one()
        full_group = self.env.ref(
            'supermarket_management.group_supermarket_full')
        user_group = self.env.ref(
            'supermarket_management.group_supermarket_user')
        manager_group = self.env.ref(
            'supermarket_management.group_supermarket_manager')
        # NOTE: no ('share', '=', False) filter — in Odoo 19 share is
        # computed from base.group_user, and group membership alone is
        # the correct scope for "supermarket staff".
        users = self.env['res.users'].search([
            ('group_ids', 'in', (user_group | manager_group).ids),
        ])
        if self.store_profile == 'supermarket':
            users.write({'group_ids': [(4, full_group.id)]})
            message = _(
                'Supermarket profile applied: the full menu set is now '
                'visible to %(count)s supermarket user(s).',
                count=len(users))
        else:
            users.write({'group_ids': [(3, full_group.id)]})
            message = _(
                'Grocery profile applied: supermarket users now see '
                'only the simple menu set (%(count)s user(s) updated). '
                'No data was changed.',
                count=len(users))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Store Profile'),
                'message': message,
                'type': 'success',
                'sticky': False,
            },
        }

    def action_set_owner_pin(self):
        self.ensure_one()
        if not self.env.user.has_group(
                'supermarket_management.group_supermarket_manager'):
            raise UserError(_('Only supermarket managers can set the '
                              'owner PIN.'))
        return {
            'type': 'ir.actions.act_window',
            'name': _('Set Owner PIN'),
            'res_model': 'supermarket.pin.set',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_company_id': self.id},
        }

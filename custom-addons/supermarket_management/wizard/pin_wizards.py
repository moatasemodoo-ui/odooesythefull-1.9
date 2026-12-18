# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError

from ..models.supermarket_dashboard import (
    PIN_HASH_PARAM, _hash_pin)


class SupermarketPinSet(models.TransientModel):
    _name = 'supermarket.pin.set'
    _description = 'Set Supermarket Owner PIN'

    company_id = fields.Many2one('res.company', string='Company')
    new_pin = fields.Char(string='New PIN', required=True)
    confirm_pin = fields.Char(string='Confirm PIN', required=True)

    def action_set_pin(self):
        self.ensure_one()
        if not self.env.user.has_group(
                'supermarket_management.group_supermarket_manager'):
            raise UserError(_('Only supermarket managers can set the '
                              'owner PIN.'))
        if len((self.new_pin or '').strip()) < 4:
            raise UserError(_('The PIN must be at least 4 characters.'))
        if self.new_pin != self.confirm_pin:
            raise UserError(_('The two PIN entries do not match.'))
        # Only the SHA-256 hash is ever stored — never the PIN itself.
        self.env['ir.config_parameter'].sudo().set_param(
            PIN_HASH_PARAM, _hash_pin(self.new_pin.strip()))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Owner PIN'),
                'message': _('The owner PIN has been set. Profit '
                             'figures on the dashboard now require it.'),
                'type': 'success',
                'sticky': False,
            },
        }


class SupermarketPinVerify(models.TransientModel):
    _name = 'supermarket.pin.verify'
    _description = 'Verify Supermarket Owner PIN'

    pin = fields.Char(string='Owner PIN', required=True)

    def action_verify(self):
        self.ensure_one()
        Dashboard = self.env['supermarket.dashboard']
        if not Dashboard.pin_is_set(self.env):
            raise UserError(_(
                'No owner PIN has been set yet. A supermarket '
                'manager sets it from the store settings.'))
        if not Dashboard.pin_check(self.env, (self.pin or '').strip()):
            raise UserError(_('Wrong PIN. Profit figures stay hidden.'))
        Dashboard.pin_grant_token(self.env, self.env.uid)
        return {
            'type': 'ir.actions.act_window',
            'name': _('Supermarket Dashboard'),
            'res_model': 'supermarket.dashboard',
            'view_mode': 'form',
            'target': 'current',
        }

# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

FARM_ACTION_XMLID = 'esy_reports_hub.action_farm_stock_moves'
FARM_LOCATION_XMLIDS = (
    'poultry_farm.stock_location_consumption',
    'poultry_farm.stock_location_production',
)


class EsyReportEntry(models.Model):
    _name = 'esy.report.entry'
    _description = 'Reports Hub Entry'
    _order = 'sector_id, sequence, id'

    name = fields.Char('Name', required=True, translate=True)
    description = fields.Char('Description', translate=True)
    sector_id = fields.Many2one(
        'esy.report.sector', string='Sector', required=True,
        ondelete='restrict', index=True)
    sequence = fields.Integer('Sequence', default=10)
    action_xmlid = fields.Char(
        'Action XML ID', required=True,
        help='Full XML ID of the original action this card opens, '
             'e.g. sale.action_order_report_all. If the module that '
             'owns the action is not installed, the card never appears.')
    active = fields.Boolean('Active', default=True)

    action_kind = fields.Char(
        'Action Kind', compute='_compute_action_info',
        help='window / report / client, from the resolved action record.')
    target_model = fields.Char(
        'Target Model', compute='_compute_action_info')
    available = fields.Boolean(
        'Available for Current User', compute='_compute_available',
        search='_search_available',
        help='True when the current user can actually open the target '
             'action: it exists in this database, its groups (if any) '
             'include the user, and the user can read its model.')

    # ------------------------------------------------------------------
    # Resolution + visibility
    # ------------------------------------------------------------------
    def _resolve_action(self):
        """Return the target action record, or an empty recordset.

        The record is sudo-browsed: action definitions are admin-only
        data (a plain user cannot even read an act_window's fields),
        while everything the hub DECIDES from the definition — group
        membership and model access — is checked explicitly against
        the target user in _is_visible_to."""
        self.ensure_one()
        if not self.action_xmlid:
            return self.env['ir.actions.actions']
        action = self.env.ref(self.action_xmlid, raise_if_not_found=False)
        return action.sudo() if action else action

    def _action_model_name(self, action):
        if not action:
            return False
        if action._name == 'ir.actions.report':
            return action.model
        return action.res_model if 'res_model' in action._fields else False

    def _is_visible_to(self, user):
        """The hub grants nothing: a card is visible only when the user
        could open the original action without the hub."""
        self.ensure_one()
        if not self.active:
            return False
        action = self._resolve_action()
        if not action:
            return False
        if 'group_ids' in action._fields and action.group_ids:
            if not (action.group_ids & user.all_group_ids):
                return False
        # Model read access gates window actions and reports. Client
        # actions are gated by their groups only (as in core): their
        # res_model is a widget implementation detail — often an
        # abstract report model with no access table of its own — and
        # the widget enforces data access when it fetches.
        if action._name in ('ir.actions.act_window', 'ir.actions.report'):
            model_name = self._action_model_name(action)
            if model_name and model_name in self.env:
                if not self.env[model_name].with_user(user).has_access('read'):
                    return False
        return True

    @api.model
    def _visible_ids_for(self, user):
        return [e.id for e in self.search([]) if e._is_visible_to(user)]

    def _compute_available(self):
        visible = set(self._visible_ids_for(self.env.user))
        for entry in self:
            entry.available = entry.id in visible

    def _search_available(self, operator, value):
        # Odoo 19 normalises ('available', '=', True) into
        # ('in', [True]) before invoking a field's search method, so
        # both spellings (and their negations) must be handled.
        visible = self._visible_ids_for(self.env.user)
        if isinstance(value, (list, tuple, set, frozenset)):
            wants_true = True in value
        else:
            wants_true = bool(value)
        positive = operator in ('=', 'in') if wants_true \
            else operator in ('!=', 'not in')
        if positive:
            return [('id', 'in', visible)]
        return [('id', 'not in', visible)]

    def _compute_action_info(self):
        for entry in self:
            action = entry._resolve_action()
            if not action:
                entry.action_kind = False
                entry.target_model = False
                continue
            entry.action_kind = {
                'ir.actions.act_window': 'window',
                'ir.actions.report': 'report',
                'ir.actions.client': 'client',
            }.get(action._name, action._name)
            entry.target_model = entry._action_model_name(action)

    # ------------------------------------------------------------------
    # Opening a card
    # ------------------------------------------------------------------
    def action_open(self):
        self.ensure_one()
        if not self._is_visible_to(self.env.user):
            raise UserError(_('هذا التقرير غير متاح لحسابك.'))
        action = self._resolve_action()
        if action._name == 'ir.actions.report':
            # A print action needs records: open the records screen of
            # the report's own model; the standard Print menu there
            # produces the original PDF unchanged.
            return {
                'type': 'ir.actions.act_window',
                'name': self.name,
                'res_model': action.model,
                'view_mode': 'list,form',
                'views': [(False, 'list'), (False, 'form')],
                'target': 'current',
                'context': {},
                'help': _(
                    '<p class="o_view_nocontent_smiling_face">'
                    'اختر سجلًا ثم اطبعه من قائمة «طباعة» في الأعلى '
                    'للحصول على التقرير بصيغة PDF.</p>'),
            }
        return action._get_action_dict()

    # ------------------------------------------------------------------
    # Farm stock-movement saved action (the owner's gap)
    # ------------------------------------------------------------------
    @api.model
    def _ensure_farm_stock_action(self):
        """Create/update the «حركة مخزون المزرعة» saved action.

        poultry_farm declares no dedicated warehouse: its daily logs move
        stock between the company's warehouse and two virtual locations
        (usage='production') — «استهلاك المزرعة» swallows feed/medicine/
        vaccine issues and «إنتاج المزرعة» sources the eggs. Every farm
        move touches at least one of those two locations, so scoping
        core's Moves History (stock.move.line) to moves touching either
        location yields exactly the farm's stock movement.
        Returns True when the action exists after the call.
        """
        if 'stock.move.line' not in self.env:
            return False
        locations = [self.env.ref(x, raise_if_not_found=False)
                     for x in FARM_LOCATION_XMLIDS]
        if not all(locations):
            return False
        loc_ids = [loc.id for loc in locations]
        domain = ['|', ('location_id', 'in', loc_ids),
                  ('location_dest_id', 'in', loc_ids)]
        core = self.env.ref('stock.stock_move_line_action',
                            raise_if_not_found=False)
        vals = {
            'name': 'حركة مخزون المزرعة',
            'res_model': 'stock.move.line',
            'view_mode': core.view_mode if core else 'list,pivot,graph',
            'domain': repr(domain),
            'context': "{'search_default_done': 1}",
            'help': '<p class="o_view_nocontent_smiling_face">'
                    'لا حركات مخزون للمزرعة بعد — ستظهر هنا حركات '
                    'السجل اليومي (علف وأدوية ولقاحات وبيض) فور تسجيلها.'
                    '</p>',
        }
        if core and core.search_view_id:
            vals['search_view_id'] = core.search_view_id.id
        existing = self.env.ref(FARM_ACTION_XMLID, raise_if_not_found=False)
        if existing:
            existing.sudo().write(vals)
            return True
        action = self.env['ir.actions.act_window'].sudo().create(vals)
        self.env['ir.model.data'].sudo().create({
            'module': 'esy_reports_hub',
            'name': 'action_farm_stock_moves',
            'model': 'ir.actions.act_window',
            'res_id': action.id,
            'noupdate': True,
        })
        return True

    @api.model
    def action_resync_farm_action(self):
        """Admin menu entry: (re)build the farm action, then open the hub."""
        self._ensure_farm_stock_action()
        return self.env['ir.actions.actions']._for_xml_id(
            'esy_reports_hub.action_esy_reports_hub')

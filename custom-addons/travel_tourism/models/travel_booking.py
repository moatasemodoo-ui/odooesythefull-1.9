from odoo import api, fields, models, _, Command
from odoo.exceptions import UserError, ValidationError
from dateutil.relativedelta import relativedelta


class TravelBooking(models.Model):
    _name = 'travel.booking'
    _description = 'Travel Booking'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'departure_date desc, id desc'

    name = fields.Char(required=True, default='New', readonly=True, copy=False, index=True)
    partner_id = fields.Many2one('res.partner', string='Customer', required=True, tracking=True, ondelete='restrict')
    booking_source_id = fields.Many2one('travel.booking.source', string='Booking Source')
    carrier_id = fields.Many2one(
        'res.partner', string='Land Transport Carrier', tracking=True,
        domain=[('is_company', '=', True)],
        help='The land-transport company this booking is placed with. '
             'Confirming the booking draws its transport amount from '
             'this carrier\'s wallet.')
    has_transport = fields.Boolean(
        string='Includes Land Transport', compute='_compute_has_transport',
        store=True)
    carrier_wallet_balance = fields.Monetary(
        string='Carrier Wallet Balance', compute='_compute_carrier_wallet',
        currency_field='currency_id')
    service_type_id = fields.Many2one('travel.service.type', required=True, ondelete='restrict')
    package_id = fields.Many2one('travel.tour.package', tracking=True, ondelete='restrict')
    destination_id = fields.Many2one('travel.destination', tracking=True, ondelete='restrict')
    booking_date = fields.Date(required=True, default=fields.Date.context_today, tracking=True)
    departure_date = fields.Date(required=True, tracking=True)
    return_date = fields.Date(tracking=True)
    adult_count = fields.Integer(default=1)
    child_count = fields.Integer(default=0)
    infant_count = fields.Integer(default=0)
    salesperson_id = fields.Many2one('res.users', default=lambda self: self.env.user)
    state = fields.Selection([
        ('draft', 'Draft'), ('quote', 'Quoted'), ('confirmed', 'Confirmed'),
        ('ticketed', 'Ticketed'), ('completed', 'Completed'), ('cancelled', 'Cancelled'),
    ], default='draft', required=True, tracking=True, index=True)
    payment_state = fields.Selection([
        ('unpaid', 'Unpaid'), ('partial', 'Partially Paid'), ('paid', 'Paid'),
    ], compute='_compute_amounts', store=True)
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    line_ids = fields.One2many('travel.booking.line', 'booking_id', string='Services')
    traveler_ids = fields.One2many('travel.booking.traveler', 'booking_id', string='Travelers')
    flight_segment_ids = fields.One2many('travel.flight.segment', 'booking_id', string='Flight Segments')
    hotel_reservation_ids = fields.One2many('travel.hotel.reservation', 'booking_id', string='Hotel Reservations')
    visa_ids = fields.One2many('travel.visa.application', 'booking_id', string='Visa Applications')
    payment_ids = fields.One2many('travel.booking.payment', 'booking_id', string='Payments')
    attachment_ids = fields.Many2many('ir.attachment', 'travel_booking_attachment_rel', 'booking_id', 'attachment_id', string='Travel Documents')
    amount_untaxed = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    amount_tax = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    amount_total = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    amount_paid = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    balance_due = fields.Monetary(compute='_compute_amounts', store=True, currency_field='currency_id')
    invoice_id = fields.Many2one('account.move', readonly=True, copy=False)
    invoice_count = fields.Integer(compute='_compute_related_counts')
    visa_count = fields.Integer(compute='_compute_related_counts')
    invoice_state = fields.Selection(related='invoice_id.payment_state', string='Invoice Payment Status', readonly=True)
    internal_notes = fields.Html()
    customer_notes = fields.Html()

    _travel_booking_name_company_uniq = models.Constraint(
        'unique(name, company_id)',
        'Booking reference must be unique per company.',
    )

    @api.depends('line_ids.subtotal', 'line_ids.tax_ids', 'line_ids.quantity', 'line_ids.unit_price', 'payment_ids.amount', 'payment_ids.state')
    def _compute_amounts(self):
        for booking in self:
            booking.amount_untaxed = sum(booking.line_ids.mapped('subtotal'))
            total = 0.0
            for line in booking.line_ids:
                taxes = line.tax_ids.compute_all(
                    line.unit_price * (1 - line.discount / 100), currency=booking.currency_id,
                    quantity=line.quantity, product=line.product_id, partner=booking.partner_id,
                ) if line.tax_ids else {'total_included': line.subtotal}
                total += taxes['total_included']
            booking.amount_total = total
            booking.amount_tax = total - booking.amount_untaxed
            booking.amount_paid = sum(booking.payment_ids.filtered(lambda payment: payment.state == 'paid').mapped('amount'))
            booking.balance_due = booking.amount_total - booking.amount_paid
            if booking.currency_id and booking.currency_id.compare_amounts(booking.amount_paid, 0) <= 0:
                booking.payment_state = 'unpaid'
            elif booking.currency_id and booking.currency_id.compare_amounts(booking.balance_due, 0) > 0:
                booking.payment_state = 'partial'
            else:
                booking.payment_state = 'paid'

    @api.depends('invoice_id', 'visa_ids')
    def _compute_related_counts(self):
        for booking in self:
            booking.invoice_count = 1 if booking.invoice_id else 0
            booking.visa_count = len(booking.visa_ids)

    @api.depends('service_type_id.service_kind',
                 'line_ids.service_type_id.service_kind')
    def _compute_has_transport(self):
        for booking in self:
            booking.has_transport = bool(booking._transport_lines()) or (
                booking.service_type_id
                and booking.service_type_id.service_kind == 'transport')

    @api.depends('carrier_id')
    def _compute_carrier_wallet(self):
        Wallet = self.env['travel.carrier.wallet']
        for booking in self:
            wallet = Wallet.search([
                ('carrier_id', '=', booking.carrier_id.id),
                ('company_id', '=', booking.company_id.id),
            ], limit=1) if booking.carrier_id else Wallet
            booking.carrier_wallet_balance = wallet.balance if wallet else 0.0

    def _transport_lines(self):
        """The booking lines that represent land transport: lines whose
        own service type is of kind 'transport'. The wallet draw follows
        the LINES (a booking may mix transport with hotels and visas)."""
        self.ensure_one()
        return self.line_ids.filtered(
            lambda line: line.service_type_id
            and line.service_type_id.service_kind == 'transport')

    def _get_transport_amount(self):
        """Total charged to the customer for the transport lines,
        tax included, computed exactly like _compute_amounts does for
        the booking total."""
        self.ensure_one()
        total = 0.0
        for line in self._transport_lines():
            if line.tax_ids:
                taxes = line.tax_ids.compute_all(
                    line.unit_price * (1 - line.discount / 100),
                    currency=self.currency_id, quantity=line.quantity,
                    product=line.product_id, partner=self.partner_id)
                total += taxes['total_included']
            else:
                total += line.subtotal
        return total

    def _wallet_for_carrier(self):
        self.ensure_one()
        if not self.carrier_id:
            return self.env['travel.carrier.wallet']
        return self.env['travel.carrier.wallet'].search([
            ('carrier_id', '=', self.carrier_id.id),
            ('company_id', '=', self.company_id.id),
        ], limit=1)

    def _wallet_draw_on_confirm(self):
        """Draw this booking's transport amount from its carrier wallet
        and credit the carrier commission. Runs exactly once per booking:
        existing draw lines make any later call a no-op."""
        self.ensure_one()
        if not self._transport_lines():
            return
        amount = self._get_transport_amount()
        if not amount:
            return
        if not self.carrier_id:
            raise UserError(_(
                'This booking includes land transport. '
                'Select the land transport carrier before confirming.'))
        wallet = self._wallet_for_carrier()
        if not wallet:
            raise UserError(_(
                'No wallet exists for the carrier "%s" yet. '
                'Create a wallet for this carrier first '
                '(Travel & Tourism > Operations > Carrier Wallets), '
                'then confirm the booking.') % self.carrier_id.display_name)
        Line = self.env['travel.carrier.wallet.line']
        already = Line.search([
            ('booking_id', '=', self.id), ('line_type', '=', 'booking_draw'),
        ], limit=1)
        if already:
            return
        Line.create({
            'wallet_id': wallet.id,
            'line_type': 'booking_draw',
            'amount': -amount,
            'booking_id': self.id,
            'note': _('Booking %s') % self.name,
        })
        commission = wallet.currency_id.round(
            amount * wallet.commission_rate / 100.0)
        if commission:
            Line.create({
                'wallet_id': wallet.id,
                'line_type': 'commission',
                'amount': commission,
                'booking_id': self.id,
                'note': _('Commission on booking %s') % self.name,
            })

    def _wallet_reverse_on_cancel(self):
        """Cancel the wallet effect of this booking with reversal lines
        (the original movements are never edited or deleted)."""
        self.ensure_one()
        Line = self.env['travel.carrier.wallet.line']
        originals = Line.search([
            ('booking_id', '=', self.id),
            ('line_type', 'in', ('booking_draw', 'commission')),
        ])
        for original in originals:
            already = Line.search([
                ('line_type', '=', 'reversal'),
                ('reversal_of_id', '=', original.id),
            ], limit=1)
            if already:
                continue
            Line.create({
                'wallet_id': original.wallet_id.id,
                'line_type': 'reversal',
                'amount': -original.amount,
                'booking_id': self.id,
                'reversal_of_id': original.id,
                'note': _('Reversal of booking %s') % self.name,
            })

    def action_open_carrier_wallet(self):
        self.ensure_one()
        wallet = self._wallet_for_carrier()
        if wallet:
            return {
                'type': 'ir.actions.act_window', 'name': _('Carrier Wallet'),
                'res_model': 'travel.carrier.wallet', 'res_id': wallet.id,
                'view_mode': 'form', 'target': 'current',
            }
        return {
            'type': 'ir.actions.act_window', 'name': _('Carrier Wallets'),
            'res_model': 'travel.carrier.wallet', 'view_mode': 'list,form',
            'domain': [('carrier_id', '=', self.carrier_id.id),
                       ('company_id', '=', self.company_id.id)],
            'context': {'default_carrier_id': self.carrier_id.id,
                        'default_company_id': self.company_id.id},
        }

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('travel.booking') or 'New'
        return super().create(vals_list)

    @api.constrains('departure_date', 'return_date', 'adult_count', 'child_count', 'infant_count')
    def _check_travel_dates_and_travelers(self):
        for booking in self:
            if booking.return_date and booking.return_date < booking.departure_date:
                raise ValidationError(_('The return date must be on or after the departure date.'))
            if booking.adult_count + booking.child_count + booking.infant_count < 1:
                raise ValidationError(_('A booking must include at least one traveler.'))

    def action_make_quote(self):
        for booking in self:
            if not booking.line_ids:
                raise UserError(_('Add at least one service before preparing a quote.'))
            booking.state = 'quote'

    def action_confirm(self):
        for booking in self:
            if booking.state not in ('draft', 'quote'):
                continue
            if booking.package_id and booking.package_id.seats_available < (booking.adult_count + booking.child_count + booking.infant_count):
                raise UserError(_('The selected tour package does not have enough seats for this booking.'))
            validity_months = int(self.env['ir.config_parameter'].sudo().get_param('travel_tourism.min_passport_validity_months', '6') or 0)
            trip_end = booking.return_date or booking.departure_date
            passport_cutoff = trip_end + relativedelta(months=validity_months) if trip_end else False
            invalid_travelers = booking.traveler_ids.filtered(
                lambda traveler: traveler.passport_expiry_date and passport_cutoff and traveler.passport_expiry_date < passport_cutoff
            )
            if invalid_travelers:
                raise UserError(_('These travelers’ passports do not meet the configured validity period: %s') % ', '.join(invalid_travelers.mapped('name')))
            booking._wallet_draw_on_confirm()
            booking.state = 'confirmed'

    def action_mark_ticketed(self):
        for booking in self:
            booking.state = 'ticketed'

    def action_complete(self):
        for booking in self:
            booking.state = 'completed'

    def action_cancel(self):
        for booking in self:
            if booking.invoice_id and booking.invoice_id.state == 'posted':
                raise UserError(_('Reverse or cancel the posted invoice before cancelling this booking.'))
            booking._wallet_reverse_on_cancel()
            booking.state = 'cancelled'

    def action_create_invoice(self):
        self.ensure_one()
        if self.invoice_id:
            return self.action_open_invoice()
        # Idempotency safeguard: reconnect an existing invoice instead of duplicating it.
        existing_invoice = self.env['account.move'].search([
            ('move_type', '=', 'out_invoice'),
            ('company_id', '=', self.company_id.id),
            ('partner_id', '=', self.partner_id.id),
            ('invoice_origin', '=', self.name),
            ('state', '!=', 'cancel'),
        ], order='id desc', limit=1)
        if existing_invoice:
            self.invoice_id = existing_invoice
            return self.action_open_invoice()
        if not self.line_ids:
            raise UserError(_('Add at least one service before creating an invoice.'))
        invoice_lines = []
        for line in self.line_ids:
            tax_ids = line.tax_ids.ids
            if not tax_ids and line.product_id:
                tax_ids = line.product_id.taxes_id.filtered(lambda tax: tax.company_id == self.company_id).ids
            invoice_lines.append(Command.create({
                'product_id': line.product_id.id or False,
                'name': line.description or line.product_id.display_name,
                'quantity': line.quantity,
                'price_unit': line.unit_price,
                'discount': line.discount,
                'tax_ids': [Command.set(tax_ids)],
            }))
        invoice = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner_id.id,
            'invoice_date': fields.Date.context_today(self),
            'currency_id': self.currency_id.id,
            'company_id': self.company_id.id,
            'invoice_origin': self.name,
            'ref': self.name,
            'invoice_line_ids': invoice_lines,
        })
        self.invoice_id = invoice
        return self.action_open_invoice()

    def action_open_invoice(self):
        self.ensure_one()
        if not self.invoice_id:
            return self.action_create_invoice()
        return {
            'type': 'ir.actions.act_window', 'name': _('Customer Invoice'),
            'res_model': 'account.move', 'res_id': self.invoice_id.id,
            'view_mode': 'form', 'target': 'current',
        }

    def action_view_visas(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window', 'name': _('Visa Applications'),
            'res_model': 'travel.visa.application', 'view_mode': 'list,form',
            'domain': [('booking_id', '=', self.id)], 'context': {'default_booking_id': self.id},
        }


class TravelBookingLine(models.Model):
    _name = 'travel.booking.line'
    _description = 'Travel Booking Service Line'
    _order = 'sequence, id'

    sequence = fields.Integer(default=10)
    booking_id = fields.Many2one('travel.booking', required=True, ondelete='cascade', index=True)
    company_id = fields.Many2one(related='booking_id.company_id', store=True, index=True)
    currency_id = fields.Many2one(related='booking_id.currency_id', store=True)
    service_type_id = fields.Many2one('travel.service.type', required=True, ondelete='restrict')
    product_id = fields.Many2one('product.product', string='Service Product')
    description = fields.Char(required=True)
    quantity = fields.Float(default=1, required=True)
    unit_price = fields.Monetary(currency_field='currency_id', required=True)
    discount = fields.Float(default=0)
    tax_ids = fields.Many2many('account.tax', string='Taxes', domain=[('type_tax_use', '=', 'sale')])
    subtotal = fields.Monetary(compute='_compute_subtotal', store=True, currency_field='currency_id')

    @api.depends('quantity', 'unit_price', 'discount')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal = line.quantity * line.unit_price * (1 - line.discount / 100)

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for line in self:
            if line.product_id:
                line.description = line.product_id.display_name
                line.unit_price = line.product_id.lst_price
                line.tax_ids = line.product_id.taxes_id.filtered(lambda tax: tax.company_id == line.booking_id.company_id)


class TravelBookingTraveler(models.Model):
    _name = 'travel.booking.traveler'
    _description = 'Traveler on Booking'
    _order = 'id'

    booking_id = fields.Many2one('travel.booking', required=True, ondelete='cascade', index=True)
    name = fields.Char(required=True)
    gender = fields.Selection([('male', 'Male'), ('female', 'Female'), ('other', 'Other')])
    birthdate = fields.Date()
    nationality_id = fields.Many2one('res.country', string='Nationality')
    passport_number = fields.Char(index=True)
    passport_country_id = fields.Many2one('res.country', string='Passport Country')
    passport_issue_date = fields.Date()
    passport_expiry_date = fields.Date()
    phone = fields.Char()
    email = fields.Char()
    attachment_ids = fields.Many2many('ir.attachment', 'travel_traveler_attachment_rel', 'traveler_id', 'attachment_id', string='Passport and Documents')
    company_id = fields.Many2one(related='booking_id.company_id', store=True, index=True)

    @api.model
    def dashboard_expiring_count(self):
        today = fields.Date.context_today(self)
        months = int(self.env['ir.config_parameter'].sudo().get_param('travel_tourism.min_passport_validity_months', '6') or 0)
        cutoff = today + relativedelta(months=months)
        return self.search_count([('passport_expiry_date', '!=', False), ('passport_expiry_date', '<=', cutoff)])


class TravelFlightSegment(models.Model):
    _name = 'travel.flight.segment'
    _description = 'Travel Flight Segment'
    _order = 'sequence, departure_datetime, id'

    sequence = fields.Integer(default=10)
    booking_id = fields.Many2one('travel.booking', required=True, ondelete='cascade', index=True)
    airline_id = fields.Many2one('res.partner', string='Airline', domain=[('is_company', '=', True)])
    airline_name = fields.Char()
    flight_number = fields.Char()
    origin_id = fields.Many2one('travel.destination', string='From')
    destination_id = fields.Many2one('travel.destination', string='To')
    departure_datetime = fields.Datetime(required=True)
    arrival_datetime = fields.Datetime()
    booking_reference = fields.Char()
    seat_number = fields.Char()
    baggage_allowance = fields.Char()
    status = fields.Selection([('planned', 'Planned'), ('confirmed', 'Confirmed'), ('changed', 'Changed'), ('cancelled', 'Cancelled')], default='planned')
    notes = fields.Char()
    company_id = fields.Many2one(related='booking_id.company_id', store=True, index=True)


class TravelHotelReservation(models.Model):
    _name = 'travel.hotel.reservation'
    _description = 'Travel Hotel Reservation'
    _order = 'checkin_date, id'

    booking_id = fields.Many2one('travel.booking', required=True, ondelete='cascade', index=True)
    hotel_id = fields.Many2one('res.partner', string='Hotel', domain=[('supplier_rank', '>', 0)])
    hotel_name = fields.Char()
    city = fields.Char()
    checkin_date = fields.Date(required=True)
    checkout_date = fields.Date(required=True)
    nights = fields.Integer(compute='_compute_nights', store=True)
    room_type = fields.Char()
    room_count = fields.Integer(default=1)
    meal_plan = fields.Selection([('room', 'Room Only'), ('breakfast', 'Breakfast'), ('half', 'Half Board'), ('full', 'Full Board'), ('all', 'All Inclusive')])
    confirmation_number = fields.Char()
    state = fields.Selection([('requested', 'Requested'), ('confirmed', 'Confirmed'), ('checked_in', 'Checked In'), ('checked_out', 'Checked Out'), ('cancelled', 'Cancelled')], default='requested')
    notes = fields.Text()
    company_id = fields.Many2one(related='booking_id.company_id', store=True, index=True)

    @api.depends('checkin_date', 'checkout_date')
    def _compute_nights(self):
        for reservation in self:
            reservation.nights = (reservation.checkout_date - reservation.checkin_date).days if reservation.checkin_date and reservation.checkout_date else 0

    @api.constrains('checkin_date', 'checkout_date', 'room_count')
    def _check_hotel_dates(self):
        for reservation in self:
            if reservation.checkin_date and reservation.checkout_date and reservation.checkout_date <= reservation.checkin_date:
                raise ValidationError(_('Hotel check-out must be after check-in.'))
            if reservation.room_count < 1:
                raise ValidationError(_('A hotel reservation must include at least one room.'))


class TravelBookingPayment(models.Model):
    _name = 'travel.booking.payment'
    _description = 'Travel Booking Payment'
    _order = 'payment_date desc, id desc'

    booking_id = fields.Many2one('travel.booking', required=True, ondelete='cascade', index=True)
    payment_date = fields.Date(required=True, default=fields.Date.context_today)
    amount = fields.Monetary(required=True, currency_field='currency_id')
    currency_id = fields.Many2one(related='booking_id.currency_id', store=True)
    method = fields.Selection([
        ('cash', 'Cash'), ('bank', 'Bank Transfer'), ('card', 'Card'),
        ('online', 'Online'), ('cheque', 'Cheque'), ('other', 'Other'),
    ], required=True, default='bank')
    reference = fields.Char()
    state = fields.Selection([('draft', 'Draft'), ('paid', 'Paid'), ('reversed', 'Reversed')], default='draft', required=True)
    account_payment_id = fields.Many2one('account.payment', readonly=True)
    attachment_ids = fields.Many2many('ir.attachment', 'travel_payment_attachment_rel', 'payment_id', 'attachment_id', string='Receipts')
    notes = fields.Char()
    company_id = fields.Many2one(related='booking_id.company_id', store=True, index=True)

    @api.onchange('booking_id')
    def _onchange_booking_id_default_deposit(self):
        for payment in self:
            if payment.booking_id and not payment.amount:
                percent = float(self.env['ir.config_parameter'].sudo().get_param('travel_tourism.default_deposit_percent', '30') or 0)
                payment.amount = payment.booking_id.amount_total * percent / 100

    @api.constrains('amount')
    def _check_payment_amount(self):
        if any(payment.amount <= 0 for payment in self):
            raise ValidationError(_('Payment amount must be greater than zero.'))

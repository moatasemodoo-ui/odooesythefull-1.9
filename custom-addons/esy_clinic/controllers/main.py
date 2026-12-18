# -*- coding: utf-8 -*-
"""Public clinic booking (stage 4).

GET  /clinic/book          — the booking form (doctor, day, hour).
POST /clinic/book/submit   — creates the appointment through
  esy.clinic.appointment.book_public, so every clinic rule
  (schedule, leave, overlap, duplicate-per-day) applies exactly
  as it does at the desk. A honeypot field silently drops bots.
The created appointment fires the WhatsApp confirmation hook
like any other booking.
"""
from datetime import timedelta

from odoo import http
from odoo.exceptions import UserError, ValidationError
from odoo.http import request


class ClinicBooking(http.Controller):

    def _render_form(self, error=None, success=None):
        doctors = request.env['esy.clinic.doctor'].sudo().search([])
        hours = ['%02d:00' % h for h in range(8, 21)]
        return request.render('esy_clinic.booking_page', {
            'doctors': doctors,
            'hours': hours,
            'error': error,
            'success': success,
        })

    @http.route('/clinic/book', type='http', auth='public',
                website=True, sitemap=False)
    def clinic_book(self, **kwargs):
        return self._render_form()

    @http.route('/clinic/book/submit', type='http', auth='public',
                website=True, methods=['POST'], sitemap=False)
    def clinic_book_submit(self, **post):
        if post.get('website'):
            # Honeypot filled: a bot. Pretend success, store nothing.
            return self._render_form(success=True)
        try:
            appt = request.env['esy.clinic.appointment'].sudo() \
                .book_public(
                    post.get('patient_name'),
                    post.get('phone'),
                    post.get('doctor_id'),
                    post.get('date'),
                    post.get('time'),
                    post.get('note', ''),
                )
        except (UserError, ValidationError) as exc:
            return self._render_form(error=str(exc))
        return self._render_form(success={
            'doctor': appt.doctor_id.name,
            'when': (appt.date_start + timedelta(hours=3)).strftime(
                '%Y-%m-%d %H:%M'),
            'patient': appt.patient_id.name,
        })

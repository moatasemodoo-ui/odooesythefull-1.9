# SPDX-License-Identifier: LGPL-3.0-or-later
from odoo import _, api, models
from odoo.exceptions import ValidationError


class ResPartner(models.Model):
    _inherit = "res.partner"

    # Phone length rule (owner order 2026-11-30: «رقم الهاتف نشتيه
    # ما يزيد عن تسعة ارقام» — a phone number must not exceed nine
    # digits). Yemeni national numbers are exactly 9 digits; the
    # international form carries those same 9 behind the +967
    # country code, so a 12-digit string starting with 967 is
    # accepted as 9 national digits. Everything else is counted
    # as dialled: letters, or a national part longer than 9
    # digits, reject the save.
    #
    # Enforced as a model constraint on `phone` — the only phone
    # field left on res.partner in Odoo 19 (`mobile` was removed
    # in 19) — so the partner form, the customer/supplier forms,
    # the API, imports and the partner created behind user
    # creation all obey the same rule; a JS-only check would
    # cover none of those paths. The constraint fires only when
    # `phone` itself is written, so a pre-existing partner whose
    # stored number breaks the rule (odoo2 carries two such test
    # numbers, counted before this round shipped) can still have
    # every OTHER field edited and saved — only entering another
    # bad number is refused, and fixing the number to a valid one
    # always saves.
    ESY_PHONE_MAX_DIGITS = 9
    ESY_YEMEN_CALLING_CODE = "967"

    @api.constrains("phone")
    def _esy_check_phone_length(self):
        for partner in self:
            phone = (partner.phone or "").strip()
            if not phone:
                continue
            digits = phone.replace(" ", "").replace("-", "")
            if digits.startswith("+"):
                digits = digits[1:]
            national = digits
            if (
                len(digits) == 12
                and digits.startswith(self.ESY_YEMEN_CALLING_CODE)
            ):
                national = digits[len(self.ESY_YEMEN_CALLING_CODE):]
            if not national.isdigit() or len(national) > self.ESY_PHONE_MAX_DIGITS:
                raise ValidationError(
                    _("The phone number must not exceed nine digits.")
                )

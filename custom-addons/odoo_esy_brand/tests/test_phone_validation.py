# SPDX-License-Identifier: LGPL-3.0-or-later
from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEsyPhoneValidation(TransactionCase):
    """Phone length rule (19.0.6.2.0): a partner phone must not
    exceed nine digits (the +967 international form counts as its
    9 national digits), enforced by a model constraint on
    res.partner.phone so UI, API and imports all obey. A partner
    whose STORED number already breaks the rule keeps every other
    field editable — the constraint fires only when phone itself
    is written."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Partner = cls.env["res.partner"]

    def _create(self, phone, name="Phone Probe"):
        return self.Partner.create({"name": name, "phone": phone})

    # -- accepted forms -------------------------------------------------
    def test_nine_digits_accepted(self):
        self.assertTrue(self._create("734255445").id)

    def test_international_967_form_accepted(self):
        self.assertTrue(self._create("+967734255445").id)

    def test_international_967_spaced_accepted(self):
        self.assertTrue(self._create("+967 734 255 445").id)

    def test_spaced_national_accepted(self):
        self.assertTrue(self._create("734 255 445").id)

    def test_empty_and_unset_accepted(self):
        self.assertTrue(self._create("").id)
        self.assertTrue(self.Partner.create({"name": "No Phone"}).id)

    # -- rejected forms -------------------------------------------------
    def test_ten_digits_rejected(self):
        with self.assertRaises(ValidationError):
            self._create("7342554450")

    def test_967_with_ten_national_digits_rejected(self):
        with self.assertRaises(ValidationError):
            self._create("+9677342554450")

    def test_foreign_number_rejected(self):
        # The exact shape of the two pre-existing odoo2 records.
        with self.assertRaises(ValidationError):
            self._create("+1 779-666-6666")

    def test_letters_rejected(self):
        with self.assertRaises(ValidationError):
            self._create("734abc445")

    def test_arabic_error_message(self):
        partner_model = self.Partner.with_context(lang="ar_001")
        with self.assertRaises(ValidationError) as ctx:
            partner_model.create({"name": "Arabic Probe", "phone": "7342554450"})
        self.assertIn("رقم الهاتف يجب ألا يزيد عن تسعة أرقام", str(ctx.exception))

    def test_write_to_bad_phone_rejected(self):
        partner = self._create("734255445")
        with self.assertRaises(ValidationError):
            partner.write({"phone": "73425544501"})

    # -- pre-existing violators stay editable ---------------------------
    def test_existing_violator_other_fields_editable(self):
        partner = self._create("734255445", name="Legacy Violator")
        # Simulate a number stored before the rule existed.
        self.env.cr.execute(
            "UPDATE res_partner SET phone = %s WHERE id = %s",
            ("+1 779-666-6666", partner.id),
        )
        partner.invalidate_recordset(["phone"])
        self.assertEqual(partner.phone, "+1 779-666-6666")
        # Unrelated edit must save…
        partner.write({"name": "Legacy Violator Edited"})
        self.assertEqual(partner.name, "Legacy Violator Edited")
        # …another bad number must not…
        with self.assertRaises(ValidationError):
            partner.write({"phone": "1234567890"})
        # …and fixing the number always saves.
        partner.write({"phone": "700000001"})
        self.assertEqual(partner.phone, "700000001")

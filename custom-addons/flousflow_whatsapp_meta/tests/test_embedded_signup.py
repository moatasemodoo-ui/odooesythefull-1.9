from odoo.exceptions import AccessError, UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install", "flousflow_whatsapp_meta")
class TestMetaEmbeddedSignup(TransactionCase):
    def test_non_admin_cannot_complete_signup(self):
        user = self.env["res.users"].create({
            "name": "Regular User",
            "login": "meta-signup-regular-user",
        })
        with self.assertRaises(AccessError):
            self.env["flousflow.whatsapp.meta.embedded.signup"].with_user(user).complete_embedded_signup(
                "code", "waba-1", "phone-1"
            )

    def test_non_admin_cannot_read_signup_settings(self):
        user = self.env["res.users"].create({
            "name": "Regular User 2",
            "login": "meta-signup-regular-user-2",
        })
        with self.assertRaises(AccessError):
            self.env["flousflow.whatsapp.meta.embedded.signup"].with_user(user).get_embedded_signup_settings()

    def test_missing_signup_params_rejected_without_network(self):
        # Fails on input validation, before any Meta call.
        with self.assertRaises(UserError):
            self.env["flousflow.whatsapp.meta.embedded.signup"].complete_embedded_signup(
                "", "", ""
            )

    def test_missing_app_credentials_rejected_without_network(self):
        # No Meta App ID / Secret is configured in the test database.
        with self.assertRaises(UserError):
            self.env["flousflow.whatsapp.meta.embedded.signup"].complete_embedded_signup(
                "some-code", "waba-1", "phone-1"
            )

    def test_signup_settings_require_app_configuration(self):
        with self.assertRaises(UserError):
            self.env["flousflow.whatsapp.meta.embedded.signup"].get_embedded_signup_settings()

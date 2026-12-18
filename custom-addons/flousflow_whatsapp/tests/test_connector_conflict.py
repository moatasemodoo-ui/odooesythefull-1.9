"""Unit test for the connector controller's IntegrityError -> 409 mapping.

The mapping is exercised without an HTTP request on purpose: _execute
only needs the callback and the (monkeypatched) _response. The live
HTTP path (a real duplicate insert through /flousflow/whatsapp/v1/*)
still needs a server run; see logs/phase5.md.
"""

try:
    from psycopg2 import IntegrityError
except ImportError:  # Odoo 19 on psycopg (v3).
    from psycopg import IntegrityError

from odoo.tests import tagged

from ..controllers.connector import FlousflowWhatsappConnectorController
from .common import WhatsAppCommon


@tagged("post_install", "-at_install", "flousflow_whatsapp")
class TestConnectorConflict(WhatsAppCommon):
    def _controller_with_capture(self):
        controller = FlousflowWhatsappConnectorController()
        captured = {}

        def fake_response(payload, status=200):
            captured["payload"] = payload
            captured["status"] = status
            return (status, payload)

        controller._response = fake_response
        return controller, captured

    def test_integrity_error_maps_to_409_conflict(self):
        controller, captured = self._controller_with_capture()

        def boom():
            raise IntegrityError("duplicate key value violates unique constraint")

        controller._execute(boom)
        self.assertEqual(captured["status"], 409)
        self.assertEqual(captured["payload"]["error"], "conflict")
        self.assertIn("idempotency", captured["payload"]["message"])

    def test_other_errors_still_map_as_before(self):
        from odoo.exceptions import ValidationError

        controller, captured = self._controller_with_capture()

        def invalid():
            raise ValidationError("bad value")

        controller._execute(invalid)
        self.assertEqual(captured["status"], 422)
        self.assertEqual(captured["payload"]["error"], "validation_error")

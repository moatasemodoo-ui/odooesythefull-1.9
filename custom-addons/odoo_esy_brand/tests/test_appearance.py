# SPDX-License-Identifier: LGPL-3.0-or-later
import json

from odoo.tests import HttpCase, TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEsyAppearance(TransactionCase):
    """Design System (owner spec 2026-11-28, sections 4 + 11): the
    per-user launcher appearance preferences exist, default to the
    spec's Medium/comfortable/auto, are writable by the user on their
    OWN record only through the self-writeable whitelist, and are
    exposed in session_info so the client paints them at boot."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.plain_user = cls.env["res.users"].create({
            "name": "Appearance Tester",
            "login": "esy_appearance_tester",
            "password": "AppearanceTest1",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id])],
        })

    def test_defaults_are_spec_medium(self):
        prefs = self.plain_user._esy_appearance()
        # Subset check: 19.0.6.0.0 added Phase B keys to the payload.
        for key, expected in {
            "esy_icon_size": "medium",
            "esy_tile_size": "medium",
            "esy_name_size": "medium",
            "esy_spacing": "comfortable",
            "esy_launcher_columns": 0,
        }.items():
            self.assertEqual(prefs[key], expected)

    def test_user_can_save_own_appearance(self):
        user = self.plain_user.with_user(self.plain_user)
        user.write({
            "esy_icon_size": "large",
            "esy_tile_size": "small",
            "esy_name_size": "large",
            "esy_spacing": "wide",
            "esy_launcher_columns": 5,
        })
        self.plain_user.invalidate_recordset()
        prefs = self.plain_user._esy_appearance()
        self.assertEqual(prefs["esy_icon_size"], "large")
        self.assertEqual(prefs["esy_tile_size"], "small")
        self.assertEqual(prefs["esy_launcher_columns"], 5)

    def test_columns_out_of_range_falls_back_to_auto(self):
        self.plain_user.write({"esy_launcher_columns": 99})
        self.assertEqual(self.plain_user._esy_appearance()["esy_launcher_columns"], 0)


@tagged("post_install", "-at_install")
class TestEsyAppearanceSessionInfo(HttpCase):
    """session_info is an HTTP-bound API (core reads request.session),
    so the exposure contract is verified over real HTTP: the logged-in
    user's saved appearance must ride in /web/session/get_session_info
    under the odoo_esy_brand key — that payload is what the brand JS
    paints from at boot."""

    def test_session_info_carries_appearance(self):
        user = self.env["res.users"].create({
            "name": "Appearance HTTP Tester",
            "login": "esy_appearance_http",
            "password": "AppearanceTest1",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
            "esy_icon_size": "small",
        })
        self.authenticate("esy_appearance_http", "AppearanceTest1")
        response = self.url_open(
            "/web/session/get_session_info",
            data=json.dumps({"jsonrpc": "2.0", "method": "call", "params": {}}),
            headers={"Content-Type": "application/json"},
        )
        payload = json.loads(response.content)
        info = payload["result"]
        self.assertIn("odoo_esy_brand", info)
        self.assertEqual(info["odoo_esy_brand"]["esy_icon_size"], "small")
        self.assertEqual(info["odoo_esy_brand"]["esy_tile_size"], "medium")
        self.assertEqual(user._esy_appearance()["esy_icon_size"], "small")


@tagged("post_install", "-at_install")
class TestEsyAppearanceSpecAdoption(TransactionCase):
    """UI-spec adoption (19.0.6.0.0, Phase B): the new appearance
    fields — icon slider, launcher background, icon card — exist
    with the spec defaults, are self-writeable, and are normalised
    by _esy_appearance() (clamps + image flag, never the binary)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env["res.users"].create({
            "name": "Adoption Tester",
            "login": "esy_adoption_tester",
            "password": "AdoptionTest1",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id])],
        })

    def test_new_field_defaults(self):
        prefs = self.user._esy_appearance()
        self.assertEqual(prefs["esy_icon_px"], 78)
        self.assertEqual(prefs["esy_launcher_bg_mode"], "gradient")
        self.assertEqual(prefs["esy_launcher_bg_color"], "#714B67")
        self.assertEqual(prefs["esy_tile_show"], True)
        self.assertEqual(prefs["esy_tile_opacity"], 100)
        self.assertEqual(prefs["esy_launcher_bg_image_set"], False)
        self.assertNotIn("esy_launcher_bg_image", prefs)

    def test_slider_clamped_to_spec_range(self):
        self.user.write({"esy_icon_px": 200, "esy_tile_size": "medium"})
        self.assertEqual(self.user._esy_appearance()["esy_icon_px"], 96)
        self.user.write({"esy_icon_px": 10})
        self.assertEqual(self.user._esy_appearance()["esy_icon_px"], 48)

    def test_legacy_step_migrates_to_slider(self):
        self.user.write({"esy_icon_px": 78, "esy_tile_size": "large"})
        self.assertEqual(self.user._esy_appearance()["esy_icon_px"], 96)
        self.user.write({"esy_tile_size": "small"})
        self.assertEqual(self.user._esy_appearance()["esy_icon_px"], 60)

    def test_background_and_card_roundtrip(self):
        user = self.user.with_user(self.user)
        user.write({
            "esy_launcher_bg_mode": "color",
            "esy_launcher_bg_color": "#123456",
            "esy_tile_show": False,
            "esy_tile_color": "#ABCDEF",
            "esy_tile_opacity": 40,
        })
        self.user.invalidate_recordset()
        prefs = self.user._esy_appearance()
        self.assertEqual(prefs["esy_launcher_bg_mode"], "color")
        self.assertEqual(prefs["esy_launcher_bg_color"], "#123456")
        self.assertEqual(prefs["esy_tile_show"], False)
        self.assertEqual(prefs["esy_tile_opacity"], 40)

    def test_invalid_values_normalised(self):
        self.user.write({
            "esy_launcher_bg_color": "not-a-color",
            "esy_tile_opacity": 500,
        })
        prefs = self.user._esy_appearance()
        self.assertEqual(prefs["esy_launcher_bg_color"], "#714B67")
        self.assertEqual(prefs["esy_tile_opacity"], 100)

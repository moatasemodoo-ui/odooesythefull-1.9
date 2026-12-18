/** @odoo-module **/
// SPDX-License-Identifier: LGPL-3.0-or-later
//
// Odoo.Esy brand: the navbar Apps (grid) button navigates DIRECTLY to
// the launcher — no dropdown at all (owner decision 2026-11-28:
// «عند الضغط ينقلني الي index الذي هي قايمه التطبيقات الثابته»).
//
// This supersedes the 2026-11-27 fix that restored core's compact
// dropdown (see navbar_apps_menu.xml, which now replaces the whole
// Dropdown with a plain button wired to the handler below).  The
// launcher (mohammed_home_launcher) is the one and only apps page of
// this system, so the button simply loads its client action.
//
// The action is referenced by its XMLID — never by a numeric id,
// which differs per database.  doAction() accepts an xmlid string
// (web/static/src/webclient/actions/action_service.js, _loadAction:
// "actionRequest is an id or an xmlid").
//
// NavBar already holds the action service (this.actionService,
// assigned in its setup()), so the patch only adds the click handler
// the brand template calls.  Ctrl+K / the type-anywhere global search
// (global_search.js) are untouched, and the small-screen branch of
// the template is untouched too (core already links it to /odoo,
// i.e. the launcher).
//
// NOTE: Odoo 19 patch() takes (objToPatch, extension) — see the
// warning in title.js of this same addon.

import { patch } from "@web/core/utils/patch";
import { NavBar } from "@web/webclient/navbar/navbar";

patch(NavBar.prototype, {
    onEsyAppsMenuClick() {
        return this.actionService.doAction(
            "mohammed_home_launcher.action_mohammed_home_launcher"
        );
    },
});

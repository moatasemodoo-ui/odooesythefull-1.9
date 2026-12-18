/** @odoo-module **/

import { patch } from "@web/core/utils/patch";
import { WebClient } from "@web/webclient/webclient";

/**
 * Odoo.Esy brand: browser tab title.
 *
 * Odoo's web client builds the tab title from the `title` service, and
 * WebClient.setup() fixes the product part to "Odoo"
 * (this.title.setParts({ zopenerp: "Odoo" })). That string lives in
 * `web` core code: it is not a setting and not an ordinary translatable
 * term, so the only way to change it without editing Odoo core is to
 * patch the WebClient. After the original setup (which assigns
 * this.title via useService("title")), this patch replaces the product
 * part with "Odoo.Esy", so tabs read "<action> - Odoo.Esy".
 *
 * No Odoo core file is modified and no core template is touched.
 * The patch point (WebClient.prototype.setup /
 * this.title.setParts({ zopenerp: ... })) was verified against Odoo 19:
 * WebClient.setup() exists and assigns this.title via useService("title")
 * (web/static/src/webclient/webclient.js), and the title service's setParts()
 * accepts any part key (web/static/src/core/browser/title_service.js).
 * NOTE: Odoo 19 changed patch() to patch(objToPatch, extension) — the old
 * 3-argument form patch(obj, "name", {...}) throws at bundle load and
 * breaks the whole web client (blank page). Verified in
 * web/static/src/core/utils/patch.js (lines 135-145): a string second
 * argument throws "Second argument is not the patch name anymore".
 */
patch(WebClient.prototype, {
    setup() {
        super.setup();
        this.title.setParts({ zopenerp: "Odoo.Esy" });
    },
});

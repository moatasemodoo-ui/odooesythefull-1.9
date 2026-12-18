/** @odoo-module **/

import { registry } from "@web/core/registry";
import { user } from "@web/core/user";
import { localization } from "@web/core/l10n/localization";

// Languages whose script runs right-to-left. Keep in sync with Odoo's
// own RTL language list; Arabic is the product's first language.
const RTL_LANG_RE = /^(ar|fa|ur|he|ps|sd)(_|-|$)/;

function computeDirection() {
    // 1. Authoritative direction: res.lang, loaded by core's localization
    //    service (localization.direction is "ltr" | "rtl" and comes from
    //    the server's lang_parameters for the user's language).
    // 2. Fallback: the user's language code (user.lang is synchronous,
    //    from the embedded session info) matched against RTL_LANG_RE.
    try {
        if (localization.direction === "rtl" || localization.direction === "ltr") {
            return localization.direction;
        }
    } catch {
        // localization not ready yet — fall through to the lang code.
        // (Accessing localization.direction before it is loaded throws;
        // the dependencies below normally make this unreachable.)
    }
    const lang = (user.lang || "").toLowerCase();
    return RTL_LANG_RE.test(lang) ? "rtl" : "ltr";
}

function applyDirection() {
    const direction = computeDirection();
    const isRTL = direction === "rtl";

    // Primary mechanism: the dir attribute. direction.scss keys off
    // html[dir="rtl"] directly, so the rules apply as soon as this
    // attribute exists.
    document.documentElement.setAttribute("dir", direction);
    document.documentElement.style.direction = direction;

    // Also set lang from the user's language (e.g. "ar-001"). Two
    // consumers need it: Minimalism's own RTL layer keys off
    // body:lang(ar) (theme.css:7-8), and core's localization service
    // reads documentElement lang as a fallback. :lang(ar) matches
    // "ar-001" by prefix, so the JS locale form is fine.
    if (user.lang) {
        document.documentElement.setAttribute("lang", user.lang);
    }

    const applyToBody = () => {
        document.body.setAttribute("dir", direction);
        document.body.style.direction = direction;
        // Also set lang on <body> itself: Minimalism's RTL layer keys
        // off body:lang(ar), and relying on inheritance from <html>
        // proved unreliable — anything that renders or rewrites body
        // attributes of its own silently disables that layer while
        // the content rules (keyed off html[dir]) keep working, which
        // is exactly the half-flipped state seen live. Setting it here
        // makes the theme layer match on its own terms.
        if (user.lang) {
            document.body.setAttribute("lang", user.lang);
        }
        // Compatibility mechanism: the o_rtl class that direction.scss
        // used to depend on. Nothing in this repo added it — that was
        // the dead mechanism — so this service adds/removes it, keeping
        // any other CSS/JS that still checks for body.o_rtl working.
        document.body.classList.toggle("o_rtl", isRTL);
        document.body.classList.toggle("o_ltr", !isRTL);
    };
    if (document.body) {
        applyToBody();
    } else {
        // The service normally starts after <body> exists; this is
        // only a guard so the class is never silently skipped.
        document.addEventListener("DOMContentLoaded", applyToBody, { once: true });
    }

    console.log("Odoo Auto Direction:", user.lang, direction);
}

function observeDirection() {
    // Self-healing (Round 7, live-verified symptom: Arabic text rendered
    // inside an LTR layout — navbar, form labels, tabs, chatter all on
    // LTR sides — even though user.lang is Arabic and this service had
    // already applied rtl once at start, so a single application is not
    // enough: anything that touches document.dir or lang after this
    // service starts silently breaks RTL). Watch the two attributes on
    // <html>; if anything changes them to the wrong value, re-apply.
    // No loop risk: applyDirection writes the expected value, and the
    // observer only reacts when the current value differs from it.
    if (typeof MutationObserver === "undefined") {
        return;
    }
    const observer = new MutationObserver(() => {
        const current = document.documentElement.getAttribute("dir");
        if (current !== computeDirection()) {
            applyDirection();
        }
    });
    observer.observe(document.documentElement, {
        attributes: true,
        attributeFilter: ["dir", "lang"],
    });
    // Watch <body> too: the theme layer reads body's dir/lang, so a
    // rewrite there must heal exactly like an <html> rewrite. Same
    // no-loop argument: applyDirection writes the expected value, and
    // this observer only reacts when the current value differs.
    const bodyObserver = new MutationObserver(() => {
        if (document.body && document.body.getAttribute("dir") !== computeDirection()) {
            applyDirection();
        }
    });
    const watchBody = () => {
        if (document.body) {
            bodyObserver.observe(document.body, {
                attributes: true,
                attributeFilter: ["dir", "lang"],
            });
        }
    };
    if (document.body) {
        watchBody();
    } else {
        document.addEventListener("DOMContentLoaded", watchBody, { once: true });
    }
}

registry.category("services").add("odoo_auto_direction", {
    // Start after core's localization service: it is the one that loads
    // res.lang (including direction) from the server, so depending on it
    // makes localization.direction available here instead of guessing
    // from the language code alone. (Core itself suggests this pattern:
    // localization.js throws "Maybe add 'localization' to your
    // dependencies?" when its data is read too early.)
    dependencies: ["localization"],
    start(env) {
        applyDirection();
        observeDirection();
        // Re-apply once the web client is mounted; by then the session
        // and core services have settled. user.lang is read fresh on
        // every call (it is a getter over the synchronously embedded
        // session info), so a later re-application can only confirm the
        // same direction.
        // Diagnose live in the browser console: this service logs
        // "Odoo Auto Direction: <lang> <direction>" on every run.
        env.bus.addEventListener("WEB_CLIENT_READY", applyDirection);
    },
});

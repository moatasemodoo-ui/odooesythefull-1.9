/** @odoo-module **/
// ESY AI Assistant — topbar systray chat widget.
//
// The widget lives on every backend page as a systray item in the
// topbar (registered in the "systray" registry at sequence 37, i.e.
// immediately after the brand's Appearance/settings item at 36 and
// the dark-mode toggle at 35). Until 19.0.1.0.4 the entry point was
// a 60px floating action button in the bottom corner; the owner
// asked for it to move into the topbar (2026-11-30) because the
// floating button overlaid page content. Clicking the systray icon
// toggles a popup chat panel anchored under the topbar, ON TOP of
// the current page — it never navigates away, never opens a new page
// and never replaces the current view. The panel can be minimized
// (header only) or closed (back to just the systray icon); closing
// it leaves the underlying page exactly as it was.
//
// Messages go to /esy_ai_assistant/chat/message (plain JSON, json2
// route). The CSRF token comes from the web client's global
// `odoo.csrf_token` (the json2 dispatcher does not enforce CSRF
// itself, so the controller validates the token). Answers arrive as
// markdown-flavoured plain text and are rendered through the safe
// mini-markdown formatter below: the raw text is HTML-escaped
// FIRST, so no HTML from the model is ever executed, and only then
// is a small formatting subset applied.

import { Component, markup, onMounted, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { _t } from "@web/core/l10n/translation";
import { useService } from "@web/core/utils/hooks";

const MESSAGE_URL = "/esy_ai_assistant/chat/message";
const STATUS_URL = "/esy_ai_assistant/chat/status";

function getCsrfToken() {
    try {
        if (typeof odoo !== "undefined" && odoo.csrf_token) {
            return odoo.csrf_token;
        }
    } catch (e) {
        // The web client always sets odoo.csrf_token; fall back to an
        // empty token and let the server report the session problem.
    }
    return "";
}

// -- safe mini-markdown ---------------------------------------------
// Model answers use a small markdown subset (**bold**, *italic*,
// bullet lines). Rendering them as plain text showed the literal
// "**" markers (owner's live screenshot, 2026-11-30). The text is
// HTML-escaped FIRST; only then are the formatting transforms
// applied, so the only tags in the result are the ones inserted
// here and their content is already-escaped text. A message that
// contains <script> or <b> therefore displays as inert text — it
// can never execute or apply. No external library is used.
function escapeHtml(text) {
    return String(text == null ? "" : text)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;")
        .replace(/'/g, "&#39;");
}

function formatInline(escapedLine) {
    return escapedLine
        .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[\s(])_([^_\n]+)_(?=[\s).,!?؟;:]|$)/g, "$1<em>$2</em>")
        .replace(/\*([^*\n]+)\*/g, "<em>$1</em>");
}

function formatMessage(text) {
    const lines = escapeHtml(text).split(/\r?\n/);
    const parts = [];
    let items = null;
    const flushList = () => {
        if (items) {
            parts.push(
                "<ul>" + items.map((item) => "<li>" + item + "</li>").join("") + "</ul>"
            );
            items = null;
        }
    };
    for (const rawLine of lines) {
        const bullet = rawLine.trim().match(/^[-*•]\s+(.*)$/);
        if (bullet) {
            if (!items) {
                items = [];
            }
            items.push(formatInline(bullet[1].trim()));
        } else {
            flushList();
            parts.push(formatInline(rawLine.trim()));
        }
    }
    flushList();
    return markup(parts.join("<br/>"));
}

class EsyAiAssistant extends Component {
    static template = "esy_ai_assistant.EsyAiAssistant";
    static props = {};

    setup() {
        this.action = useService("action");
        this.ui = {
            title: _t("AI Assistant"),
            subtitle: _t("Ask about the system or your company data"),
            welcome: _t(
                "Hello! I am the Odoo.Esy smart assistant. Ask me how to use the system, or about your sales, stock, customers and invoices."
            ),
            placeholder: _t("Type your question here…"),
            send: _t("Send"),
            close: _t("Close"),
            minimize: _t("Minimize"),
            maximize: _t("Maximize"),
            settings: _t("Settings"),
            keyWarning: _t(
                "The Gemini API key is not set yet. Ask the administrator to set it in the AI Assistant Settings."
            ),
            error: _t("Something went wrong. Please try again."),
        };
        // The welcome message goes through the same escape-then-format
        // path as every chat message (see formatMessage above).
        this.ui.welcomeHtml = formatMessage(this.ui.welcome);
        this.state = useState({
            open: false,
            minimized: false,
            busy: false,
            statusLoaded: false,
            hasKey: true,
            isAdmin: false,
            settingsActionId: null,
            messages: [],
        });
        this.inputRef = useRef("input");
        this.messagesRef = useRef("messages");
        onMounted(() => {
            this.loadStatus();
        });
    }

    // -- status ------------------------------------------------------
    async loadStatus() {
        try {
            const data = await this.postJson(STATUS_URL, {});
            if (data && !data.error) {
                this.state.hasKey = !!data.has_api_key;
                this.state.isAdmin = !!data.is_admin;
                this.state.settingsActionId = data.settings_action_id || null;
            }
        } catch (e) {
            // If the status check fails, keep hasKey true; sending a
            // message will surface the real error instead.
        }
        this.state.statusLoaded = true;
    }

    postJson(url, payload) {
        return fetch(url, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ ...payload, csrf_token: getCsrfToken() }),
        }).then((resp) => resp.json());
    }

    // -- panel -------------------------------------------------------
    toggleOpen() {
        this.state.open = !this.state.open;
        if (this.state.open) {
            this.state.minimized = false;
            this.focusInput();
        }
    }

    close() {
        this.state.open = false;
        this.state.minimized = false;
    }

    toggleMinimize() {
        this.state.minimized = !this.state.minimized;
        if (!this.state.minimized) {
            this.focusInput();
        }
    }

    openSettings() {
        if (this.state.settingsActionId) {
            this.action.doAction(this.state.settingsActionId);
        }
    }

    focusInput() {
        requestAnimationFrame(() => {
            if (this.inputRef.el) {
                this.inputRef.el.focus();
            }
        });
    }

    scrollDown() {
        requestAnimationFrame(() => {
            const el = this.messagesRef.el;
            if (el) {
                el.scrollTop = el.scrollHeight;
            }
        });
    }

    // -- chat --------------------------------------------------------
    addMessage(role, text) {
        // Every message (user, assistant, error) is rendered through
        // the same escape-then-format path; `text` stays the raw
        // string, `html` is the safe formatted rendering of it.
        this.state.messages.push({ role, text, html: formatMessage(text) });
    }

    async sendMessage(ev) {
        ev.preventDefault();
        const input = this.inputRef.el;
        const text = (input && input.value ? input.value : "").trim();
        if (!text || this.state.busy) {
            return;
        }
        this.addMessage("user", text);
        if (input) {
            input.value = "";
        }
        this.state.busy = true;
        this.scrollDown();
        try {
            const data = await this.postJson(MESSAGE_URL, { message: text });
            if (data && data.answer) {
                // A successful answer proves an API key exists (the
                // server cannot answer without one), so the no-key
                // banner — fetched when the popup opened — is stale
                // and must not linger over a working chat.
                this.state.hasKey = true;
                this.addMessage("assistant", data.answer);
            } else if (data && data.error) {
                this.addMessage("error", data.error);
            } else {
                this.addMessage("error", this.ui.error);
            }
        } catch (e) {
            this.addMessage("error", this.ui.error);
        }
        this.state.busy = false;
        this.scrollDown();
        this.focusInput();
    }
}

// Systray placement (owner decision, 2026-11-30): sequence 37 puts
// the icon immediately after odoo_esy_brand.appearance (sequence 36,
// the sliders "settings" icon) in the topbar systray cluster, with
// minimalism_theme.mode (35, dark-mode toggle) on its other side.
registry.category("systray").add(
    "esy_ai_assistant.chat",
    { Component: EsyAiAssistant },
    { sequence: 37 }
);

/** @odoo-module **/
// Flous Flow WhatsApp — topbar systray item with unread badge and
// unread-conversations panel (19.0.1.9.0, owner order 2026-11-30).
//
// Placement: registered in the "systray" registry at sequence 38,
// i.e. immediately after the ESY AI Assistant (sequence 37) and the
// brand Appearance item (36), so the WhatsApp glyph sits right
// beside the AI assistant in the topbar in both AR RTL and EN LTR.
//
// Data comes from ONE server method,
// flousflow.whatsapp.conversation.inbox_systray_unread (@api.model,
// kwargs-only — the call_kw lesson), which applies the inbox's own
// visibility: WhatsApp group membership plus the conversation record
// rules. Users without any WhatsApp group get has_access=false and
// the item renders nothing at all.
//
// "Unread" is the shared team's read state (see
// conversation.unread_count): inbound customer messages whose
// conversation nobody on the team has opened yet. Opening a
// conversation in the inbox clears it server-side
// (inbox_load_messages), so the badge decrements on its own after a
// panel click-through; the optimistic update below only covers the
// moments until the next refresh confirms it.
//
// Refresh: on mount, on panel open, on the module's own bus channel
// (flousflow_whatsapp.message — the same realtime events the inbox
// consumes, delivered to the same _realtime_users), and on a modest
// 60-second interval for everything the bus cannot reach. No new
// realtime infrastructure.

import { Component, onMounted, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

const REFRESH_INTERVAL_MS = 60000;
const PANEL_LIMIT = 20;
const STORAGE_KEY = "flousflow_whatsapp.open_conversation";

export class FlousflowWhatsappSystray extends Component {
    static template = "flousflow_whatsapp.WhatsappSystray";
    static props = {};

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.busService = useService("bus_service");
        this.state = useState({
            loaded: false,
            hasAccess: false,
            total: 0,
            conversations: [],
            open: false,
            inboxActionId: null,
        });
        this.ui = {
            title: _t("WhatsApp"),
            panelTitle: _t("Unread WhatsApp messages"),
            empty: _t("No unread messages"),
            openInbox: _t("Open WhatsApp inbox"),
            snippetTypes: {
                image: _t("Image"),
                video: _t("Video"),
                audio: _t("Voice message"),
                document: _t("Document"),
                location: _t("Location"),
                sticker: _t("Sticker"),
            },
        };
        this._refreshTimer = null;
        this._busTimer = null;
        this._confirmTimer = null;
        this.onBusMessage = () => {
            // A burst of inbound messages arrives as several bus
            // events; collapse them into one refresh.
            if (this._busTimer) {
                clearTimeout(this._busTimer);
            }
            this._busTimer = setTimeout(() => this.load(), 400);
        };
        this.onDocumentClick = (event) => {
            if (
                this.state.open &&
                !event.target.closest(".ff-wa-systray")
            ) {
                this.state.open = false;
            }
        };
        onMounted(() => {
            document.addEventListener("click", this.onDocumentClick);
            this.busService.subscribe(
                "flousflow_whatsapp.message",
                this.onBusMessage
            );
            this._refreshTimer = setInterval(
                () => this.load(),
                REFRESH_INTERVAL_MS
            );
            this.load();
        });
        onWillUnmount(() => {
            document.removeEventListener("click", this.onDocumentClick);
            this.busService.unsubscribe(
                "flousflow_whatsapp.message",
                this.onBusMessage
            );
            if (this._refreshTimer) {
                clearInterval(this._refreshTimer);
            }
            if (this._busTimer) {
                clearTimeout(this._busTimer);
            }
            if (this._confirmTimer) {
                clearTimeout(this._confirmTimer);
            }
        });
    }

    async load() {
        try {
            const data = await this.orm.call(
                "flousflow.whatsapp.conversation",
                "inbox_systray_unread",
                [],
                { limit: PANEL_LIMIT }
            );
            if (data) {
                this.state.hasAccess = Boolean(data.has_access);
                this.state.total = data.total_unread || 0;
                this.state.conversations = data.conversations || [];
                this.state.inboxActionId = data.inbox_action_id || null;
            }
        } catch {
            // A failed refresh keeps the last known state; the next
            // bus event, panel open or interval tick retries.
        }
        this.state.loaded = true;
    }

    get badgeText() {
        return this.state.total > 99 ? "99+" : String(this.state.total);
    }

    toggle() {
        this.state.open = !this.state.open;
        if (this.state.open) {
            this.load();
        }
    }

    initials(name) {
        const words = String(name || "").trim().split(/\s+/).filter(Boolean);
        if (!words.length) {
            return "?";
        }
        return words
            .slice(0, 2)
            .map((word) => word[0])
            .join("")
            .toUpperCase();
    }

    snippetOf(row) {
        if (row.snippet) {
            return row.snippet;
        }
        return this.ui.snippetTypes[row.snippet_type] || "";
    }

    timeOf(row) {
        const value = row.snippet_at || row.last_message_at;
        if (!value) {
            return "";
        }
        const parsed = new Date(
            String(value).replace(" ", "T") +
                (String(value).endsWith("Z") ? "" : "Z")
        );
        if (isNaN(parsed.getTime())) {
            return "";
        }
        const now = new Date();
        const sameDay =
            parsed.getFullYear() === now.getFullYear() &&
            parsed.getMonth() === now.getMonth() &&
            parsed.getDate() === now.getDate();
        if (sameDay) {
            return parsed.toLocaleTimeString([], {
                hour: "2-digit",
                minute: "2-digit",
            });
        }
        return parsed.toLocaleDateString([], {
            day: "2-digit",
            month: "2-digit",
        });
    }

    async openConversation(row) {
        this.state.open = false;
        // Deep-link hand-off, two channels: the client action params
        // (read by the inbox deep-link patch) and sessionStorage as a
        // fallback in case the params do not survive the action
        // plumbing. The patch consumes and clears both.
        try {
            sessionStorage.setItem(
                STORAGE_KEY,
                JSON.stringify({ id: row.id, row: row.inbox_row })
            );
        } catch {
            // Private-mode storage failures must not block navigation.
        }
        // Optimistic badge: the inbox open clears this conversation
        // server-side; the confirmation refresh below reconciles.
        this.state.total = Math.max(0, this.state.total - row.unread_count);
        this.state.conversations = this.state.conversations.filter(
            (conversation) => conversation.id !== row.id
        );
        await this.action.doAction({
            type: "ir.actions.client",
            tag: "flousflow_whatsapp.inbox",
            name: this.ui.title,
            params: {
                conversation_id: row.id,
                conversation_row: row.inbox_row,
            },
        });
        this._confirmTimer = setTimeout(() => this.load(), 1500);
    }

    async openInbox() {
        this.state.open = false;
        if (this.state.inboxActionId) {
            await this.action.doAction(this.state.inboxActionId);
        } else {
            await this.action.doAction(
                "flousflow_whatsapp.action_whatsapp_inbox"
            );
        }
    }
}

// Systray placement: sequence 38 — immediately beside the ESY AI
// Assistant (sequence 37) in the topbar cluster.
registry.category("systray").add(
    "flousflow_whatsapp.unread",
    { Component: FlousflowWhatsappSystray },
    { sequence: 38 }
);

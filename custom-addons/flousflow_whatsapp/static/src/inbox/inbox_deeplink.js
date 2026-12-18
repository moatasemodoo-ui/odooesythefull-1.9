/** @odoo-module **/
// Flous Flow WhatsApp — inbox deep-link preselection (19.0.1.9.0).
//
// The systray unread panel (and any future caller) opens the inbox
// for ONE conversation: it executes the inbox client action with
// params {conversation_id, conversation_row} and mirrors the same
// hand-off into sessionStorage as a fallback. The stock inbox
// ignores action params and auto-selects the first conversation of
// its first page; this patch teaches it to honour the hand-off:
// after the normal load, if a target was handed over and is not the
// current selection, select it — using the row already loaded in
// the first page when present, otherwise the row carried in the
// hand-off (its fields are exactly the inbox row field set, read
// server-side under the caller's own record rules, so a forged id
// the caller cannot read simply yields no row and no selection).
// selectConversation then loads the thread and acquires the lock
// through the inbox's existing paths — which is also what clears
// the conversation's unread counter server-side.
//
// Everything is best-effort and wrapped: a malformed hand-off can
// never break the inbox, which keeps its stock behaviour.

import { patch } from "@web/core/utils/patch";
import { WhatsappInbox } from "./inbox";

const STORAGE_KEY = "flousflow_whatsapp.open_conversation";

function readHandoff(component) {
    const params = component.props?.action?.params || {};
    if (params.conversation_id) {
        return {
            id: params.conversation_id,
            row: params.conversation_row || null,
        };
    }
    try {
        const raw = sessionStorage.getItem(STORAGE_KEY);
        if (raw) {
            sessionStorage.removeItem(STORAGE_KEY);
            const parsed = JSON.parse(raw);
            if (parsed && parsed.id) {
                return { id: parsed.id, row: parsed.row || null };
            }
        }
    } catch {
        // Storage may be unavailable (private mode); params remain.
    }
    return null;
}

patch(WhatsappInbox.prototype, {
    async loadConversations() {
        await super.loadConversations(...arguments);
        try {
            const handoff = readHandoff(this);
            if (!handoff || this.state.selected?.id === handoff.id) {
                return;
            }
            let row = this.state.conversations.find(
                (conversation) => conversation.id === handoff.id
            );
            if (!row && handoff.row && handoff.row.id === handoff.id) {
                row = handoff.row;
            }
            if (row) {
                await this.selectConversation(row);
            }
        } catch {
            // Deep-linking is an enhancement; the inbox already
            // loaded normally above.
        }
    },
});

/** @odoo-module **/

import { registry } from "@web/core/registry";

// Default page size for the inbox. The server clamps limit to 1..100;
// 50 keeps the first paint fast while showing a useful list.
const PAGE_SIZE = 50;

function normalizeConversations(result) {
    // The server returns a page dict; older mocks return a plain array.
    if (Array.isArray(result)) {
        return {
            conversations: result,
            total: result.length,
            offset: 0,
            limit: result.length,
            has_more: false,
        };
    }
    return result;
}

function normalizeMessages(result) {
    if (Array.isArray(result)) {
        return {
            messages: result,
            total: result.length,
            offset: 0,
            limit: result.length,
            has_more: false,
        };
    }
    return result;
}

export const whatsappInboxService = {
    dependencies: ["orm"],
    start(env, { orm }) {
        return {
            // Server-side search + pagination (flousflow.whatsapp.
            // conversation.inbox_search_conversations): one page at a
            // time instead of the old searchRead(..., limit=100).
            // search matches the customer name, phone, linked contact
            // name, conversation reference, and message text.
            async loadConversations(search = "", offset = 0, limit = PAGE_SIZE) {
                const result = await orm.call(
                    "flousflow.whatsapp.conversation",
                    "inbox_search_conversations",
                    [],
                    { search, offset, limit }
                );
                return normalizeConversations(result);
            },
            // One page of messages, newest page first (the server
            // returns it chronologically). offset counts messages
            // already shown, so the next call loads older messages.
            async loadMessages(conversationId, offset = 0, limit = PAGE_SIZE) {
                const result = await orm.call(
                    "flousflow.whatsapp.message",
                    "inbox_load_messages",
                    [],
                    { conversation_id: conversationId, offset, limit }
                );
                return normalizeMessages(result);
            },
            getLockInfo(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation", "get_write_lock_info", [[conversationId]]
                );
            },
            acquireLock(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation", "acquire_write_lock", [[conversationId]]
                );
            },
            claimConversation(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation",
                    "claim_and_acquire_write_lock",
                    [[conversationId]]
                );
            },
            heartbeat(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation", "heartbeat_write_lock", [[conversationId]]
                );
            },
            releaseLock(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation", "release_write_lock", [[conversationId], "close"]
                );
            },
            send(payload) {
                return orm.call("flousflow.whatsapp.message", "queue_outbound", [payload]);
            },
            openLead(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation", "action_open_lead_wizard", [[conversationId]]
                );
            },
            loadDocumentActions(conversationId) {
                return orm.call(
                    "flousflow.whatsapp.conversation", "get_document_actions", [[conversationId]]
                );
            },
            openDocumentWizard(conversationId, providerKey) {
                return orm.call(
                    "flousflow.whatsapp.conversation",
                    "action_open_document_wizard",
                    [[conversationId], providerKey]
                );
            },
            // Round 4 (2026-11-24): Lead permission for the current
            // user, decided on the server (see
            // flousflow.whatsapp.conversation.inbox_lead_access). The
            // inbox hides the Lead button when can_write_lead is
            // false (e.g. Executive Viewer, read-only). A plain
            // boolean is accepted for older mocks / tests.
            getLeadAccess() {
                return orm.call(
                    "flousflow.whatsapp.conversation", "inbox_lead_access", []
                ).then((result) => {
                    if (typeof result === "boolean") {
                        return { can_write_lead: result, can_read_lead: result, is_executive_viewer: false };
                    }
                    return result || { can_write_lead: false, can_read_lead: false, is_executive_viewer: false };
                });
            },
        };
    },
};

registry.category("services").add("flousflowWhatsappInbox", whatsappInboxService);

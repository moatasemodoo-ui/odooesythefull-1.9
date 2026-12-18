/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useRef, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";
import { formatConversationLabel } from "./phone_format";
import { attachmentContentUrl, audioFilename, chooseRecorderMimeType } from "./audio";

const MAX_FILE_BYTES = 10 * 1024 * 1024;
const ALLOWED_FILE_TYPES = [
    "image/jpeg", "image/png", "application/pdf", "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "audio/ogg", "audio/mpeg", "audio/mp4",
    "audio/webm",
];
const MAX_RECORDING_SECONDS = 5 * 60;

// crypto.randomUUID() exists only in secure contexts (HTTPS / localhost).
// The system is legitimately served over plain HTTP by IP or LAN name, where
// the browser withholds it and sending crashed with "crypto.randomUUID is
// not a function" (seen live 2026-11-30). crypto.getRandomValues is NOT
// secure-context restricted, so build a UUIDv4-shaped key from it instead,
// with a last-resort timestamp+random key (uniqueness is all the server
// needs from an idempotency key).
function newIdempotencyKey() {
    if (globalThis.crypto?.randomUUID) {
        return crypto.randomUUID();
    }
    if (globalThis.crypto?.getRandomValues) {
        const bytes = crypto.getRandomValues(new Uint8Array(16));
        bytes[6] = (bytes[6] & 0x0f) | 0x40;
        bytes[8] = (bytes[8] & 0x3f) | 0x80;
        const hex = [...bytes].map((b) => b.toString(16).padStart(2, "0")).join("");
        return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
    }
    return `key-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

export class WhatsappInbox extends Component {
    static template = "flousflow_whatsapp.WhatsappInbox";
    static props = { action: { type: Object, optional: true }, "*": true };

    setup() {
        this.inbox = useService("flousflowWhatsappInbox");
        this.notification = useService("notification");
        this.action = useService("action");
        this.busService = useService("bus_service");
        this.fileInput = useRef("fileInput");
        this.state = useState({
            loading: true,
            conversations: [],
            conversationsHasMore: false,
            conversationsTotal: 0,
            loadingMoreConversations: false,
            searchQuery: "",
            selected: null,
            messages: [],
            messagesHasMore: false,
            messagesTotal: 0,
            loadingOlderMessages: false,
            lock: { locked: false, owned_by_me: false },
            draft: "",
            attachment: null,
            sending: false,
            filter: "all",
            documentActions: [],
            recording: false,
            recordingSeconds: 0,
            recordingPreviewUrl: "",
            externalReplyDetected: false,
            // Round 4 (2026-11-24): Lead write permission, decided on
            // the server (inbox_lead_access) and loaded in onWillStart.
            // Fail-closed default (false): the Lead button stays hidden
            // until the server confirms the user may write leads, so an
            // Executive Viewer never sees a button that would fail.
            // Round 5 (2026-11-24): canReadLead likewise comes from
            // the server. A read-only user (Executive Viewer) gets a
            // "View Lead" button ONLY for a conversation that already
            // has a linked lead (see canViewLead); with no linked lead
            // there is no button at all, never a create path.
            canWriteLead: false,
            canReadLead: false,
        });
        this.heartbeatTimer = null;
        this.refreshTimer = null;
        this.fallbackTimer = null;
        this.searchTimer = null;
        this.mediaRecorder = null;
        this.recordingStream = null;
        this.recordingTimer = null;
        this.cancelCurrentRecording = false;
        this.onRealtimeMessage = (payload) => this.handleRealtimeMessage(payload);
        this.busService.subscribe("flousflow_whatsapp.message", this.onRealtimeMessage);
        onWillStart(async () => {
            // Round 4 (2026-11-24): ask the server whether this user
            // may write CRM leads before showing the Lead button. A
            // failed check keeps canWriteLead false (fail closed); the
            // server still enforces the permission in
            // action_open_lead_wizard, so hiding is display-only.
            try {
                const access = await this.inbox.getLeadAccess();
                this.state.canWriteLead = Boolean(access?.can_write_lead);
                this.state.canReadLead = Boolean(access?.can_read_lead);
            } catch {
                this.state.canWriteLead = false;
                this.state.canReadLead = false;
            }
            await this.loadConversations();
            // Phase 8 (2026-11-24): the 5s fallback used to trigger a FULL
            // workspace reload (first page of conversations + latest
            // messages + lock info). It now refreshes only the first
            // page of the conversation list; message reloads still
            // happen on real bus events via scheduleRealtimeRefresh().
            this.fallbackTimer = setInterval(() => this.refreshConversationList(), 5000);
        });
        onWillUnmount(() => {
            this.busService.unsubscribe("flousflow_whatsapp.message", this.onRealtimeMessage);
            if (this.refreshTimer) clearTimeout(this.refreshTimer);
            if (this.fallbackTimer) clearInterval(this.fallbackTimer);
            if (this.searchTimer) clearTimeout(this.searchTimer);
            this.cancelRecording();
            this.revokeRecordingPreview();
            this.cleanupLock();
        });
    }

    get filteredConversations() {
        if (this.state.filter === "unassigned") {
            return this.state.conversations.filter((item) => !item.assigned_user_id);
        }
        if (this.state.filter === "breached") {
            return this.state.conversations.filter((item) => item.sla_state === "breached");
        }
        return this.state.conversations;
    }

    get canSend() {
        return Boolean(
            this.state.selected && this.state.lock?.owned_by_me &&
            (this.state.draft.trim() || this.state.attachment) &&
            !this.state.sending && !this.state.recording
        );
    }

    // Round 5 (2026-11-24): a read-only user (Executive Viewer) may
    // VIEW the linked lead of the selected conversation, nothing
    // else: can_read_lead without can_write_lead, and only when a
    // lead is actually linked. Writers keep the Open/Create button.
    get canViewLead() {
        return Boolean(
            this.state.canReadLead && !this.state.canWriteLead &&
            this.state.selected?.lead_id
        );
    }

    get showLeadButton() {
        return Boolean(this.state.canWriteLead || this.canViewLead);
    }

    get isLeadButtonDisabled() {
        // View-only opens an existing lead: no lock ownership needed.
        if (this.canViewLead) return false;
        return Boolean(!this.state.selected?.lead_id && !this.state.lock.owned_by_me);
    }

    // Label via _t() (not a literal in the template) so it is
    // translatable: "View Lead" for the read-only viewer, "Open
    // Lead" / "Create Lead" for writers as before.
    leadButtonLabel() {
        if (this.canViewLead) return _t("View Lead");
        return this.state.selected?.lead_id ? _t("Open Lead") : _t("Create Lead");
    }

    leadButtonTitle() {
        if (this.canViewLead) return _t("Open the linked CRM lead (read-only)");
        if (!this.state.selected?.lead_id && !this.state.lock.owned_by_me) {
            return _t("Assign the conversation to yourself first");
        }
        return "";
    }

    // Search placeholder via _t() (not a literal in the template):
    // OWL template attribute values are not extracted for translation,
    // so a hardcoded placeholder would stay in English (live symptom:
    // "Search name, phone or message…" in an otherwise Arabic inbox).
    searchPlaceholder() {
        return _t("Search name, phone or message…");
    }

    conversationLabel(conversation) {
        return formatConversationLabel(
            conversation?.partner_id?.[1],
            conversation?.customer_display_name,
            conversation?.customer_phone_normalized,
        );
    }

    attachmentUrl(message) {
        return attachmentContentUrl(message?.attachment_id);
    }

    attachmentDownloadUrl(message) {
        const url = this.attachmentUrl(message);
        return url ? url.replace("download=false", "download=true") : "";
    }

    formatFileSize(bytes) {
        const size = Number(bytes || 0);
        if (!size) return "";
        if (size < 1024 * 1024) return `${Math.ceil(size / 1024)} KB`;
        return `${(size / (1024 * 1024)).toFixed(1)} MB`;
    }

    receiptIcon(message) {
        if (message.direction !== "outbound") return "";
        return { queued: "clock-o", sending: "clock-o", sent: "check", delivered: "check",
            read: "check", failed: "exclamation-triangle" }[message.state] || "";
    }

    receiptTitle(message) {
        return { queued: "Queued", sending: "Sending", sent: "Sent", delivered: "Delivered",
            read: "Read", failed: "Failed" }[message.state] || message.state;
    }

    get recordingTime() {
        const minutes = Math.floor(this.state.recordingSeconds / 60);
        const seconds = String(this.state.recordingSeconds % 60).padStart(2, "0");
        return `${minutes}:${seconds}`;
    }

    scheduleRealtimeRefresh(payload = null) {
        if (payload?.conversation_id && this.state.selected?.id &&
            payload.conversation_id !== this.state.selected.id) {
            this.refreshConversationList();
            return;
        }
        if (this.refreshTimer) {
            clearTimeout(this.refreshTimer);
        }
        this.refreshTimer = setTimeout(() => {
            this.refreshTimer = null;
            void this.refreshWorkspace();
        }, 100);
    }

    handleRealtimeMessage(payload) {
        const isSelectedExternalReply = Boolean(
            payload?.conversation_id === this.state.selected?.id &&
            payload?.direction === "outbound" &&
            payload?.source === "whatsapp_device"
        );
        if (isSelectedExternalReply && this.state.lock?.owned_by_me) {
            this.stopHeartbeat();
            this.state.lock = { ...this.state.lock, locked: false, owned_by_me: false };
            this.state.externalReplyDetected = true;
            this.notification.add(
                _t("A reply was sent from the WhatsApp phone. Review it before continuing; your draft was preserved."),
                { type: "warning", sticky: true },
            );
        }
        this.scheduleRealtimeRefresh(payload);
    }

    // One page from the server (or a plain array from a mocked
    // service in tests). Keeps has_more/total in state so the
    // "Load more" buttons know whether another page exists.
    async loadConversationsPage(offset) {
        const page = await this.inbox.loadConversations(this.state.searchQuery, offset);
        const rows = Array.isArray(page) ? page : page.conversations || [];
        this.state.conversationsHasMore = Array.isArray(page) ? false : Boolean(page.has_more);
        this.state.conversationsTotal = Array.isArray(page) ? rows.length : page.total || rows.length;
        return rows;
    }

    async loadMessagesPage(conversationId, offset) {
        const page = await this.inbox.loadMessages(conversationId, offset);
        const messages = Array.isArray(page) ? page : page.messages || [];
        this.state.messagesHasMore = Array.isArray(page) ? false : Boolean(page.has_more);
        this.state.messagesTotal = Array.isArray(page) ? messages.length : page.total || messages.length;
        return messages;
    }

    onSearchInput(event) {
        this.state.searchQuery = event.target.value;
        if (this.searchTimer) {
            clearTimeout(this.searchTimer);
        }
        // Debounced server search: one request per pause in typing,
        // reloading the first page for the new query.
        this.searchTimer = setTimeout(() => {
            this.searchTimer = null;
            void this.loadConversations();
        }, 300);
    }

    async loadMoreConversations() {
        if (this.state.loadingMoreConversations || !this.state.conversationsHasMore) {
            return;
        }
        this.state.loadingMoreConversations = true;
        try {
            const rows = await this.loadConversationsPage(this.state.conversations.length);
            const known = new Set(this.state.conversations.map((item) => item.id));
            this.state.conversations = [
                ...this.state.conversations,
                ...rows.filter((item) => !known.has(item.id)),
            ];
        } catch {
            this.notification.add(_t("Could not load more conversations."), { type: "danger" });
        } finally {
            this.state.loadingMoreConversations = false;
        }
    }

    async loadOlderMessages() {
        if (!this.state.selected?.id || this.state.loadingOlderMessages || !this.state.messagesHasMore) {
            return;
        }
        this.state.loadingOlderMessages = true;
        try {
            const older = await this.loadMessagesPage(this.state.selected.id, this.state.messages.length);
            this.state.messages = [...older, ...this.state.messages];
        } catch {
            this.notification.add(_t("Could not load older messages."), { type: "danger" });
        } finally {
            this.state.loadingOlderMessages = false;
        }
    }

    async refreshConversationList() {
        try {
            // The 5s fallback reloads only the first page for the
            // current search; deeper pages are reloaded on demand.
            this.state.conversations = await this.loadConversationsPage(0);
        } catch {
            // The fallback timer or next bus event retries without interrupting the agent.
        }
    }

    async refreshWorkspace() {
        try {
            const conversations = await this.loadConversationsPage(0);
            this.state.conversations = conversations;
            if (this.state.selected?.id) {
                const selected = conversations.find((item) => item.id === this.state.selected.id);
                if (selected) {
                    this.state.selected = selected;
                    [this.state.messages, this.state.lock] = await Promise.all([
                        this.loadMessagesPage(selected.id, 0),
                        this.inbox.getLockInfo(selected.id),
                    ]);
                }
            }
        } catch {
            // Keep the current screen usable during a transient connection interruption.
        }
    }

    async openLead() {
        // Round 4 (2026-11-24): client-side guard matching the hidden
        // button; the server enforces the same rule in
        // action_open_lead_wizard, so this only avoids a doomed RPC.
        // Round 5 (2026-11-24): a read-only viewer may also open the
        // linked lead (view-only); anyone else without write access
        // still cannot.
        if (!this.state.selected?.id) return;
        if (!this.state.canWriteLead && !this.canViewLead) return;
        try {
            const action = await this.inbox.openLead(this.state.selected.id);
            await this.action.doAction(action);
        } catch (error) {
            const message = error?.data?.message || error?.message ||
                _t("The CRM lead could not be opened.");
            this.notification.add(message, { type: "danger" });
        }
    }

    async openDocumentWizard(providerKey) {
        if (!this.state.selected?.id) return;
        try {
            const action = await this.inbox.openDocumentWizard(
                this.state.selected.id, providerKey
            );
            await this.action.doAction(action);
        } catch {
            this.notification.add(_t("The document could not be prepared for WhatsApp."), {
                type: "danger",
            });
        }
    }

    async loadConversations() {
        this.state.loading = true;
        try {
            this.state.conversations = await this.loadConversationsPage(0);
            if (!this.state.selected && this.state.conversations.length) {
                await this.selectConversation(this.state.conversations[0]);
            }
        } catch {
            this.notification.add(_t("Could not load WhatsApp conversations."), { type: "danger" });
        } finally {
            this.state.loading = false;
        }
    }

    async selectConversation(conversation) {
        if (!conversation?.id) {
            return;
        }
        if (this.state.selected?.id === conversation.id) {
            return;
        }
        await this.cleanupLock();
        this.cancelRecording();
        this.revokeRecordingPreview();
        this.state.selected = conversation;
        this.state.messages = [];
        this.state.lock = { locked: false, owned_by_me: false };
        this.state.attachment = null;
        this.state.documentActions = [];
        this.state.externalReplyDetected = false;
        try {
            [this.state.messages, this.state.documentActions] = await Promise.all([
                this.loadMessagesPage(conversation.id, 0),
                this.inbox.loadDocumentActions(conversation.id),
            ]);
            try {
                await this.inbox.acquireLock(conversation.id);
            } catch {
                // Read access is intentional when another employee owns the lock.
            }
            this.state.lock = await this.inbox.getLockInfo(conversation.id);
            if (this.state.lock.owned_by_me) {
                this.startHeartbeat();
            }
        } catch {
            this.notification.add(_t("Could not open this WhatsApp conversation."), { type: "danger" });
        }
    }

    async claimConversation() {
        if (!this.state.selected?.id) {
            return;
        }
        try {
            this.state.lock = await this.inbox.claimConversation(this.state.selected.id);
            this.state.selected.assigned_user_id = [
                this.state.lock.assigned_user_id,
                this.state.lock.assigned_user_name,
            ];
            this.startHeartbeat();
        } catch {
            this.state.lock = await this.inbox.getLockInfo(this.state.selected.id);
            this.notification.add(_t("This conversation could not be assigned to you."), {
                type: "warning",
            });
        }
    }

    async resumeAfterExternalReply() {
        if (!this.state.selected?.id) return;
        try {
            await this.inbox.acquireLock(this.state.selected.id);
            this.state.lock = await this.inbox.getLockInfo(this.state.selected.id);
            this.state.externalReplyDetected = false;
            this.startHeartbeat();
        } catch (error) {
            const reason = error?.data?.message || error?.message ||
                _t("The conversation could not be reopened for replies.");
            this.notification.add(reason, { type: "warning" });
        }
    }

    startHeartbeat() {
        this.stopHeartbeat();
        this.heartbeatTimer = setInterval(async () => {
            if (!this.state.selected?.id) {
                this.stopHeartbeat();
                return;
            }
            try {
                await this.inbox.heartbeat(this.state.selected.id);
                this.state.lock = await this.inbox.getLockInfo(this.state.selected.id);
            } catch {
                this.stopHeartbeat();
                this.state.lock = await this.inbox.getLockInfo(this.state.selected.id);
            }
        }, 30000);
    }

    stopHeartbeat() {
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
        }
    }

    async cleanupLock() {
        this.stopHeartbeat();
        if (this.state?.selected && this.state.lock?.owned_by_me) {
            try {
                await this.inbox.releaseLock(this.state.selected.id);
            } catch {
                // Lease expiry remains the crash-safe fallback.
            }
        }
    }

    async onFileChange(event) {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (!file) {
            return;
        }
        if (file.type.startsWith("video/") || !ALLOWED_FILE_TYPES.includes(file.type)) {
            this.notification.add(_t("Video or unsupported files cannot be sent."), { type: "warning" });
            return;
        }
        if (file.size > MAX_FILE_BYTES) {
            this.notification.add(_t("The file exceeds the 10 MB limit."), { type: "warning" });
            return;
        }
        this.state.attachment = {
            filename: file.name,
            mimetype: file.type,
            content: await this.fileToBase64(file),
        };
    }

    fileToBase64(file) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
            reader.onerror = reject;
            reader.readAsDataURL(file);
        });
    }

    removeAttachment() {
        this.state.attachment = null;
        this.revokeRecordingPreview();
    }

    async startRecording() {
        if (!this.state.lock?.owned_by_me || this.state.recording) return;
        if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
            this.notification.add(_t("Audio recording is not supported by this browser."), {
                type: "warning",
            });
            return;
        }
        const mimetype = chooseRecorderMimeType((candidate) => MediaRecorder.isTypeSupported(candidate));
        if (!mimetype) {
            this.notification.add(_t("No supported audio recording format is available."), {
                type: "warning",
            });
            return;
        }
        try {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
            const recorder = new MediaRecorder(stream, { mimeType: mimetype, audioBitsPerSecond: 64000 });
            const chunks = [];
            this.cancelCurrentRecording = false;
            this.recordingStream = stream;
            this.mediaRecorder = recorder;
            recorder.addEventListener("dataavailable", (event) => {
                if (event.data?.size) chunks.push(event.data);
            });
            recorder.addEventListener("stop", async () => {
                this.stopRecordingTimer();
                this.stopRecordingTracks();
                this.state.recording = false;
                if (this.cancelCurrentRecording) return;
                const blob = new Blob(chunks, { type: recorder.mimeType || mimetype });
                if (!blob.size) {
                    this.notification.add(_t("The voice recording was empty."), { type: "warning" });
                    return;
                }
                if (blob.size > MAX_FILE_BYTES) {
                    this.notification.add(_t("The recording exceeds the 10 MB limit."), { type: "warning" });
                    return;
                }
                this.revokeRecordingPreview();
                this.state.recordingPreviewUrl = URL.createObjectURL(blob);
                this.state.attachment = {
                    filename: audioFilename(blob.type),
                    mimetype: blob.type,
                    content: await this.fileToBase64(blob),
                };
            }, { once: true });
            recorder.start(1000);
            this.state.recording = true;
            this.state.recordingSeconds = 0;
            this.recordingTimer = setInterval(() => {
                this.state.recordingSeconds += 1;
                if (this.state.recordingSeconds >= MAX_RECORDING_SECONDS) this.stopRecording();
            }, 1000);
        } catch (error) {
            this.cleanupRecording();
            const denied = error?.name === "NotAllowedError" || error?.name === "SecurityError";
            this.notification.add(
                denied ? _t("Microphone permission was denied.") : _t("The microphone could not be started."),
                { type: "danger" },
            );
        }
    }

    toggleRecording() {
        if (this.state.recording) this.stopRecording();
        else void this.startRecording();
    }

    stopRecording() {
        if (this.mediaRecorder?.state === "recording") this.mediaRecorder.stop();
    }

    cancelRecording() {
        if (!this.state.recording && !this.mediaRecorder) return;
        this.cancelCurrentRecording = true;
        if (this.mediaRecorder?.state === "recording") this.mediaRecorder.stop();
        this.cleanupRecording();
    }

    cleanupRecording() {
        this.stopRecordingTimer();
        this.stopRecordingTracks();
        this.mediaRecorder = null;
        if (this.state) {
            this.state.recording = false;
            this.state.recordingSeconds = 0;
        }
    }

    stopRecordingTimer() {
        if (this.recordingTimer) clearInterval(this.recordingTimer);
        this.recordingTimer = null;
    }

    stopRecordingTracks() {
        for (const track of this.recordingStream?.getTracks?.() || []) track.stop();
        this.recordingStream = null;
    }

    revokeRecordingPreview() {
        if (this.state?.recordingPreviewUrl) URL.revokeObjectURL(this.state.recordingPreviewUrl);
        if (this.state) this.state.recordingPreviewUrl = "";
    }

    async sendMessage() {
        if (!this.canSend) {
            return;
        }
        const payload = {
            conversation_id: this.state.selected.id,
            client_idempotency_key: newIdempotencyKey(),
            body: this.state.draft.trim(),
            message_type: this.state.attachment
                ? (this.state.attachment.mimetype.startsWith("image/") ? "image" :
                    this.state.attachment.mimetype.startsWith("audio/") ? "audio" : "document")
                : "text",
            ...this.state.attachment,
        };
        this.state.sending = true;
        try {
            await this.inbox.send(payload);
            this.state.draft = "";
            this.state.attachment = null;
            this.revokeRecordingPreview();
            this.state.messages = await this.loadMessagesPage(this.state.selected.id, 0);
        } catch (error) {
            const reason = error?.data?.message || error?.message ||
                _t("Message was not queued. Your draft was preserved.");
            this.notification.add(reason, {
                type: "danger",
            });
        } finally {
            this.state.sending = false;
        }
    }
}

registry.category("actions").add("flousflow_whatsapp.inbox", WhatsappInbox);

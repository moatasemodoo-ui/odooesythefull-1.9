/** @odoo-module **/

const RECORDER_MIME_TYPES = [
    "audio/ogg;codecs=opus",
    "audio/mp4",
    "audio/webm;codecs=opus",
    "audio/webm",
];

export function attachmentContentUrl(attachment) {
    const id = Array.isArray(attachment) ? Number(attachment[0]) : Number(attachment || 0);
    return id > 0 ? `/web/content/${id}?download=false` : "";
}

export function chooseRecorderMimeType(isTypeSupported) {
    return RECORDER_MIME_TYPES.find((mimetype) => isTypeSupported(mimetype)) || "";
}

export function audioFilename(mimetype, timestamp = Date.now()) {
    const normalized = String(mimetype || "").toLowerCase();
    const extension = normalized.includes("ogg") ? "ogg" : normalized.includes("mp4") ? "m4a" : "webm";
    return `voice-${timestamp}.${extension}`;
}

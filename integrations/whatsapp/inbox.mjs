// These previews are display-only. They never enter the assistant command queue.
import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { join } from "node:path";

export function inboxPreview(message) {
    const key = message.key;
    if (!key?.id || key.fromMe || !/@(s\.whatsapp\.net|lid|g\.us)$/.test(key.remoteJid)) return;
    const body = message.message;
    if (!body || body.viewOnceMessage || body.viewOnceMessageV2 || body.ephemeralMessage) return;
    const text = body.conversation || body.extendedTextMessage?.text ||
        (body.audioMessage && "[Voice note]") || (body.imageMessage && "[Image]") ||
        (body.videoMessage && "[Video]") || (body.documentMessage && "[Document]");
    if (!text) return;
    return { id: key.id, at: Number(message.messageTimestamp) || Date.now()/1000,
        sender: (message.pushName || key.remoteJid.split("@")[0]).slice(0, 80),
        text: text.replace(/\s+/g, " ").slice(0, 240) };
}

const rows = [];
export function updateInbox(messages) {
    if (!process.env.LOCALAPPDATA) return;
    try {
        const root = join(process.env.LOCALAPPDATA, "LEO", "activity");
        const path = join(root, "inbox.json");
        for (const message of messages) {
            const item = inboxPreview(message);
            if (item && !rows.some(r => r.id === item.id)) rows.unshift(item);
        }
        rows.sort((a,b) => b.at-a.at);
        rows.splice(20);
        while (rows.length && rows.at(-1).at < Date.now()/1000-86400) rows.pop();
        if (!rows.length) return rmSync(path, {force:true});
        mkdirSync(root, {recursive:true});
        writeFileSync(path, JSON.stringify(rows), {mode:0o600});
    } catch { /* Preview failures must not interrupt the bridge. */ }
}
setInterval(() => updateInbox([]), 3600000).unref();

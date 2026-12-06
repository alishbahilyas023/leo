// Admit fresh, supported messages sent by this linked account to its own chat.

import { proto } from "@whiskeysockets/baileys";

export const MAX_VOICE_BYTES = 2 * 1024 * 1024;
const MAX_AGE_SECONDS = 5 * 60;

export function userJid(jid) {
    if (typeof jid !== "string") return null;
    const match = /^(\d{1,25})(?::\d+)?@(s\.whatsapp\.net|c\.us|lid)$/.exec(jid);
    if (!match) return null;
    return `${match[1]}@${match[2] === "c.us" ? "s.whatsapp.net" : match[2]}`;
}

export function classify(message, ownJids, nowSeconds, notBefore = 0, reject = () => null) {
    const key = message.key;
    const jid = userJid(key?.remoteJid);
    if (key?.fromMe !== true || !jid || !ownJids.has(jid)) return reject("sender mismatch");
    if (typeof key.id !== "string" || !/^[\w-]{1,128}$/.test(key.id)) return reject("invalid message ID");
    const timestamp = Number(message.messageTimestamp);
    if (!Number.isSafeInteger(timestamp) || timestamp <= 0) return reject("invalid timestamp");
    if (timestamp > nowSeconds + 60) return reject(`timestamp ${timestamp - nowSeconds}s ahead of PC`);
    if (timestamp < nowSeconds - MAX_AGE_SECONDS) return reject(`timestamp ${nowSeconds - timestamp}s behind PC`);
    if (timestamp < notBefore) return reject(`timestamp ${notBefore - timestamp}s before bridge startup`);
    const content = message.message?.ephemeralMessage?.message ?? message.message;
    const text = content?.conversation ?? content?.extendedTextMessage?.text;
    if (typeof text === "string" && text.trim() && text.length <= 4000) {
        return { kind: "text", jid, id: key.id, text: text.trim() };
    }
    const audio = content?.audioMessage;
    if (audio?.ptt === true) {
        if ((audio.fileLength != null && !within(audio.fileLength, MAX_VOICE_BYTES)) ||
            (audio.seconds != null && !within(audio.seconds, 30))) return reject("voice note exceeds limits");
        return { kind: "voice", jid, id: key.id };
    }
    if (message.messageStubType === proto.WebMessageInfo.StubType.CIPHERTEXT) {
        return reject("Baileys could not decrypt the message");
    }
    if (!content) return reject("message has no readable content");
    if (content.protocolMessage) return reject("WhatsApp protocol update");
    return reject("unsupported or empty content");
}

function within(value, limit) {
    const number = Number(value);
    return Number.isFinite(number) && number >= 0 && number <= limit;
}

export async function collectVoice(stream) {
    const chunks = [];
    let bytes = 0;
    for await (const chunk of stream) {
        bytes += chunk.length;
        if (bytes > MAX_VOICE_BYTES) throw new Error("Voice note exceeds the 2 MiB limit.");
        chunks.push(Buffer.from(chunk));
    }
    const audio = Buffer.concat(chunks, bytes);
    if (audio.subarray(0, 4).toString("ascii") !== "OggS") {
        throw new Error("Voice note is not Ogg/Opus.");
    }
    return audio;
}

export function voiceMediaHost(message) {
    const content = message.message?.ephemeralMessage?.message ?? message.message;
    const { url, directPath } = content?.audioMessage ?? {};
    if (directPath != null && (typeof directPath !== "string" ||
        !directPath.startsWith("/") || /^[\/][\/\\]/.test(directPath) || directPath.includes("\\"))) {
        throw new BridgeMessageError("WhatsApp returned an invalid voice-note path.");
    }
    if (!url && directPath) return "mmg.whatsapp.net";
    try {
        const parsed = new URL(url);
        if (parsed.protocol === "https:" && parsed.hostname.endsWith(".whatsapp.net") &&
            !parsed.username && !parsed.password && !parsed.port) return parsed.hostname;
    } catch {
        // Invalid or absent URLs cannot become network destinations.
    }
    throw new BridgeMessageError("The voice note does not point to WhatsApp media storage.");
}

export function messageHandler({ journal, ask, download, send, report, progress = () => {},
    trace = () => {}, beginActivity = () => () => {}, now = Date.now }) {
    let pending = 0;
    let tail = Promise.resolve();
    const notBefore = Math.floor(now() / 1000);

    return function onUpsert(event, ownJids) {
        // Baileys can deliver phone messages as append after a brief reconnect.
        // The timestamp and exact self-chat checks still reject old history.
        if (event.type !== "notify" && event.type !== "append") return tail;
        for (const message of event.messages) {
            const input = classify(message, ownJids, Math.floor(now() / 1000), notBefore, reason => {
                if (ownJids.has(userJid(message.key?.remoteJid))) {
                    trace(`Self-chat update ignored (${event.type}; ${reason}).`);
                }
                return null;
            });
            if (!input) continue;
            if (journal.isReply(input.id)) continue;
            if (pending >= 6) {
                report("LEO is busy. Send the request again once a reply arrives.");
                break;
            }
            if (!journal.claim(input.id, now())) continue;
            pending += 1;
            progress(input.kind);
            tail = tail.then(async () => {
                const endActivity = beginActivity();
                try {
                    const request = input.kind === "voice" ? await download(message) : input.text;
                    const answer = await ask(input.kind, request);
                    await send(input, answer, journal.replyId(input.id));
                } catch (error) {
                    report(error instanceof BridgeMessageError ? error.message :
                        "Could not complete a WhatsApp request. Check the connection or try again.");
                } finally {
                    endActivity();
                    pending -= 1;
                }
            });
        }
        return tail;
    };
}

export class BridgeMessageError extends Error {}

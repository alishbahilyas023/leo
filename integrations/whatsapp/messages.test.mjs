import assert from "node:assert/strict";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { generateWAMessageFromContent, proto } from "@whiskeysockets/baileys";
import { openJournal } from "./journal.mjs";
import { normalizePhone } from "./pairing.mjs";
import { decodeFileDelivery, deliverWhatsAppFile } from "./send-file.mjs";
import { classify, collectVoice, MAX_VOICE_BYTES, messageHandler, userJid, voiceMediaHost } from "./messages.mjs";

const now = 1_800_000_000;
const phone = "15551234567@s.whatsapp.net";
const lid = "321@lid";
const self = new Set([phone, lid]);

test("phone pairing accepts international numbers and rejects local numbers", () => {
    assert.equal(normalizePhone("+92 300-1234567"), "923001234567");
    assert.throws(() => normalizePhone("03001234567"), /country code/);
    assert.throws(() => normalizePhone("+92 300 1234567 x5"), /country code/);
});

function message(id, content, key = {}, timestamp = now) {
    return { key: { id, fromMe: true, remoteJid: phone, ...key }, messageTimestamp: timestamp, message: content };
}

test("only fresh messages sent by the owner to the exact self chat are admitted", () => {
    assert.equal(userJid("15551234567:12@s.whatsapp.net"), phone);
    assert.equal(classify(message("p", { conversation: "  Hi  " }), self, now).text, "Hi");
    for (const input of [
        message("p", { conversation: "hi" }, { fromMe: false }),
        message("p", { conversation: "hi" }, { remoteJid: "11@g.us" }),
        message("p", { conversation: "hi" }, { remoteJid: "15551234567@lid", remoteJidAlt: phone }),
        message("p", { conversation: "hi" }, {}, now - 301),
        message("p", { audioMessage: { ptt: false } }),
        message("p", { audioMessage: { ptt: true, seconds: 31 } }),
    ]) assert.equal(classify(input, self, now), null);
    const voice = message("v", { ephemeralMessage: { message: { audioMessage: { ptt: true, seconds: 3 } } } },
        { remoteJid: lid });
    assert.equal(classify(voice, self, now).kind, "voice");
});

test("rejected self-chat updates can be diagnosed without logging message data", () => {
    const reportReason = input => classify(input, self, now, now, reason => reason);
    assert.equal(reportReason(message("id", { conversation: "private" }, {}, now - 10)),
        "timestamp 10s before bridge startup");
    assert.equal(reportReason({ ...message("id"), messageStubType: proto.WebMessageInfo.StubType.CIPHERTEXT }),
        "Baileys could not decrypt the message");
    assert.equal(reportReason(message("id", { protocolMessage: {} })), "WhatsApp protocol update");
});

test("the journal survives restart, rejects duplicate ids and marks Baileys reply ids", () => {
    const directory = mkdtempSync(join(tmpdir(), "leo-wa-test-"));
    try {
        const first = openJournal(directory);
        let reply;
        try {
            assert.throws(() => openJournal(directory), /Another LEO/);
            assert(first.claim("incoming", now * 1000));
            assert(!first.claim("incoming", now * 1000 + 1));
            reply = first.replyId("incoming");
            assert.match(reply, /^3EB0[0-9A-F]{18}$/);
            const generated = generateWAMessageFromContent(phone, { conversation: "OK" }, {
                messageId: reply, userJid: phone,
            });
            assert.equal(generated.key.id, reply);
        } finally {
            first.close();
        }
        const reopened = openJournal(directory);
        try {
            assert(reopened.isReply(reply));
            assert(!reopened.claim("incoming", now * 1000 + 2));
        } finally {
            reopened.close();
        }
    } finally {
        rmSync(directory, { recursive: true });
    }
});

test("the bridge serializes text and voice, ignores history and suppresses replies", async () => {
    const seen = new Set();
    const results = [];
    const reports = [];
    let active = false;
    let completed = 0;
    const onUpsert = messageHandler({
        journal: {
            isReply: id => id.startsWith("reply-"),
            replyId: id => "reply-" + id,
            claim: id => !seen.has(id) && Boolean(seen.add(id)),
        },
        beginActivity() {
            assert.equal(active, false);
            active = true;
            return () => {
                active = false;
                completed += 1;
            };
        },
        ask: async (kind, input) => {
            assert(active);
            return kind === "voice" ? Buffer.concat([input, Buffer.from(" output")]) : "text output";
        },
        download: async () => {
            assert(active);
            return Buffer.from("audio");
        },
        send: async (input, answer, id) => {
            assert(active);
            results.push([input.kind, String(answer), id]);
        },
        report: text => reports.push(text),
        now: () => now * 1000,
    });
    const text = message("t", { conversation: "Text" });
    const voice = message("v", { audioMessage: { ptt: true } }, { remoteJid: lid });
    await onUpsert({ type: "append", messages: [message("old", { conversation: "History" }, {}, now - 90)] }, self);
    await onUpsert({ type: "notify", messages: [
        text, text, voice, message("reply-t", { conversation: "An echo" }),
        message("reply-v", { audioMessage: { ptt: true } }),
        message("before-start", { conversation: "Old message" }, {}, now - 10),
    ] }, self);
    await onUpsert({ type: "append", messages: [
        text, message("fresh-append", { conversation: "New after reconnect" }),
        message("other-append", { conversation: "Other chat" }, { remoteJid: "42@lid" }),
    ] }, self);
    assert.deepEqual(results, [["text", "text output", "reply-t"], ["voice", "audio output", "reply-v"],
        ["text", "text output", "reply-fresh-append"]]);
    assert.deepEqual(reports, []);
    assert.equal(completed, 3);
    assert.equal(active, false);
});

test("audio input is bounded and the downloader accepts only WhatsApp media origins", async () => {
    assert.equal(voiceMediaHost(message("v", { audioMessage: { directPath: "/v/t62/a" } })), "mmg.whatsapp.net");
    assert.throws(() => voiceMediaHost(message("v", { audioMessage: { url: "http://127.0.0.1/audio" } })),
        /WhatsApp media/);
    assert.throws(() => voiceMediaHost(message("v", { audioMessage: { directPath: "//example.net/voice" } })),
        /invalid/);
    await assert.rejects(collectVoice([Buffer.alloc(MAX_VOICE_BYTES + 1)]), /exceeds/);
    await assert.rejects(collectVoice([Buffer.from("invalid")]), /Ogg/);
    assert.equal((await collectVoice([Buffer.from("OggS0")])).length, 5);
});

test("attachment delivery checks the exact WhatsApp number and sends once", async () => {
    const delivery = decodeFileDelivery({
        recipient: "923001234567", filename: "report.pdf", data: Buffer.from("sample").toString("base64"),
    });
    const calls = [];
    const socket = {
        onWhatsApp: async () => [{ jid: "923001234567@s.whatsapp.net", exists: true }],
        sendMessage: async (target, payload) => {
            calls.push([target, payload.fileName, String(payload.document)]);
            return { key: { id: "receipt" } };
        },
    };
    assert.match(await deliverWhatsAppFile(socket, delivery, () => true), /Submitted/);
    assert.deepEqual(calls, [["923001234567@s.whatsapp.net", "report.pdf", "sample"]]);
    assert.match(await deliverWhatsAppFile(socket, delivery, () => false), /disconnected/);
    socket.onWhatsApp = async () => [{ jid: "321@lid", exists: true }];
    assert.match(await deliverWhatsAppFile(socket, delivery, () => true), /not sent/);
    assert.equal(calls.length, 1);
    const selfDelivery = { ...delivery, recipient: "self" };
    assert.match(await deliverWhatsAppFile(socket, selfDelivery, () => true, "321@lid"), /Attached/);
    assert.equal(calls.at(-1)[0], "321@lid");
    assert.throws(() => decodeFileDelivery({ ...delivery, data: "--invalid--" }), /attachment/);
});

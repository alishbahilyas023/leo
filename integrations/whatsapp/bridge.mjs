// Linked-device bridge for a single account's WhatsApp "Message yourself" chat.

import { mkdir, lstat } from "node:fs/promises";
import { rmSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import makeWASocket, {
    Browsers, DisconnectReason, downloadMediaMessage, useMultiFileAuthState,
} from "@whiskeysockets/baileys";
import qrcode from "qrcode-terminal";
import imageQr from "qrcode";
import { updateInbox } from "./inbox.mjs";
import { beginWhatsAppActivity } from "./activity.mjs";
import { openJournal } from "./journal.mjs";
import { startWebhook } from "./local-api.mjs";
import { createNewsOutbox } from "./news-outbox.mjs";
import { askPhone } from "./pairing.mjs";
import { deliverWhatsAppFile } from "./send-file.mjs";
import { collectVoice, messageHandler, userJid, voiceMediaHost } from "./messages.mjs";

const project = fileURLToPath(new URL("../../", import.meta.url));
const report = message => console.error(`LEO WhatsApp: ${message}`);
const silent = { level: "silent", child: () => silent };
for (const level of ["trace", "debug", "info", "warn", "error", "fatal"]) silent[level] = () => {};

async function main() {
    const usePairingCode = process.argv.includes("--pair-code");
    if (!process.env.LOCALAPPDATA) throw new Error("Windows Local AppData is required for WhatsApp credentials.");
    const root = join(process.env.LOCALAPPDATA, "LEO", "whatsapp");
    const auth = join(root, "auth");
    await mkdir(auth, { recursive: true });
    if ((await lstat(root)).isSymbolicLink() || (await lstat(auth)).isSymbolicLink()) {
        throw new Error("Choose a regular Local AppData directory for WhatsApp credentials.");
    }
    const journal = openJournal(root);
    const pairingImage = join(root, "pairing.png");
    let qrGeneration = 0;
    function clearPairingImage() {
        qrGeneration += 1;
        try {
            rmSync(pairingImage, { force: true });
        } catch {
            report("Could not remove the expired pairing image.");
        }
    }
    clearPairingImage();
    let current;
    let ready = false;
    let stopped = false;
    let restart;
    let api;
    let newsOutbox;
    let reconnectMs = 1000;
    let saves = Promise.resolve();

    function shutdown(code = 0) {
        if (stopped) return;
        stopped = true;
        clearPairingImage();
        ready = false;
        clearTimeout(restart);
        current?.end(undefined);
        api?.close();
        newsOutbox?.close();
        void saves.finally(() => {
            journal.close();
            process.exitCode = code;
        });
    }

    process.once("SIGINT", () => shutdown());
    process.once("SIGTERM", () => shutdown());
    try {
        const { state, saveCreds } = await useMultiFileAuthState(auth);
        if (process.argv.includes("--background") && !state.creds.registered) {
            throw new Error("Pair WhatsApp interactively before enabling background startup.");
        }
        api = await startWebhook(join(project, ".venv", "Scripts", "python.exe"), project, () => {
            report("The local webhook stopped. Restart the bridge.");
            shutdown(1);
        });
        if (stopped) {
            api.close();
            return;
        }
        const phoneNumber = usePairingCode && !state.creds.registered ? await askPhone() : null;
        let pairingCodeShown = false;
        if (phoneNumber) console.log("Phone-number pairing selected. Waiting for WhatsApp to request a code.");

        function ownJids(socket) {
            return new Set([socket.user?.id, socket.user?.lid, socket.user?.phoneNumber,
                state.creds.me?.id, state.creds.me?.lid, state.creds.me?.phoneNumber]
                .map(userJid).filter(Boolean));
        }

        newsOutbox = await createNewsOutbox(root, {
            journal,
            isReady: () => ready && !stopped && Boolean(current),
            async send(text, messageId) {
                const socket = current;
                if (!ready || stopped || !socket) throw new Error("Self chat is disconnected.");
                const addresses = [...ownJids(socket)];
                const jid = addresses.find(address => address.endsWith("@s.whatsapp.net")) ||
                    addresses.find(address => address.endsWith("@lid"));
                if (!jid) throw new Error("No paired self-chat address.");
                await socket.sendMessage(jid, { text, linkPreview: null }, { messageId });
            },
            report,
        });
        newsOutbox.start();
        const aliases = new Set();
        const handler = messageHandler({
            journal,
            beginActivity: () => beginWhatsAppActivity(process.env.LOCALAPPDATA),
            ask(kind, value) {
                if (stopped) throw new Error("Bridge is shutting down.");
                return api.ask(kind, value);
            },
            async download(message) {
                const host = voiceMediaHost(message);
                const stream = await downloadMediaMessage(message, "stream", {
                    host, options: { signal: AbortSignal.timeout(30_000), redirect: "error" },
                });
                return collectVoice(stream);
            },
            async send(input, answer, messageId) {
                if (!ready || stopped || !(ownJids(current).has(input.jid) || aliases.has(input.jid))) {
                    throw new Error("The self chat is no longer connected.");
                }
                const socket = current;
                if (input.kind === "text" && typeof answer !== "string") {
                    answer = await deliverWhatsAppFile(
                        socket, answer, () => ready && !stopped && current === socket, input.jid,
                    );
                    if (!ready || stopped || current !== socket) {
                        throw new Error("The self chat disconnected after handling the attachment.");
                    }
                }
                const content = input.kind === "voice"
                    ? { audio: answer, mimetype: "audio/ogg; codecs=opus", ptt: true }
                    : { text: answer, linkPreview: null };
                await socket.sendMessage(input.jid, content, { messageId });
            },
            report,
            progress: kind => console.log(`LEO accepted a self-chat ${kind === "voice" ? "voice note" : "text message"}.`),
            trace: message => {
                if (process.argv.includes("--trace-self")) console.log(message);
            },
        });

        function connect() {
            if (stopped) return;
            let pairingRequested = false;
            const socket = makeWASocket({
                auth: state, logger: silent, browser: Browsers.windows("Chrome"),
                syncFullHistory: false, shouldSyncHistoryMessage: () => false,
                markOnlineOnConnect: false, emitOwnEvents: false, getMessage: async () => undefined,
            });
            current = socket;
            aliases.clear();
            socket.ev.on("creds.update", () => {
                if (stopped || current !== socket) return;
                saves = saves.then(() => saveCreds()).catch(() => {
                    report("Could not save linked-device credentials.");
                    shutdown(1);
                });
            });
            socket.ev.on("connection.update", ({ connection, qr, lastDisconnect }) => {
                if (stopped || current !== socket) return;
                if (qr && phoneNumber && !pairingRequested && !pairingCodeShown && !state.creds.registered) {
                    pairingRequested = true;
                    void socket.requestPairingCode(phoneNumber).then(code => {
                        if (stopped || current !== socket || ready) return;
                        pairingCodeShown = true;
                        console.log(`LEO pairing code: ${code}`);
                        console.log("On your phone: Linked devices → Link a device → Link with phone number instead.");
                    }).catch(() => {
                        if (stopped || current !== socket) return;
                        report("Could not request a pairing code. Restart and check the number and connection.");
                        shutdown(1);
                    });
                }
                if (qr && process.argv.includes("--background")) {
                    report("WhatsApp needs to be linked again interactively.");
                    shutdown(1);
                    return;
                }
                if (qr && !usePairingCode) {
                    console.log("QR mode. To pair by phone number, stop the bridge and run npm.cmd run pair --prefix integrations/whatsapp.");
                    console.log("On your phone, open WhatsApp → Linked devices → Link a device and scan this QR.");
                    qrcode.generate(qr, { small: true });
                    const generation = ++qrGeneration;
                    void imageQr.toBuffer(qr, { width: 640, margin: 4 }).then(image => {
                        if (stopped || current !== socket || generation !== qrGeneration) return;
                        writeFileSync(pairingImage, image);
                        console.log('For a full-size QR, run this in another PowerShell window:');
                        console.log(String.raw`Start-Process "$env:LOCALAPPDATA\LEO\whatsapp\pairing.png"`);
                    }).catch(() => report("Could not save the pairing image. Use the terminal QR."));
                }
                if (connection === "open") {
                    clearPairingImage();
                    ready = true;
                    reconnectMs = 1000;
                    console.log("LEO WhatsApp is connected. Send a text or English voice note in Message yourself.");
                }
                if (connection === "close") {
                    clearPairingImage();
                    ready = false;
                    current = undefined;
                    const status = lastDisconnect?.error?.output?.statusCode;
                    if ([DisconnectReason.loggedOut, DisconnectReason.badSession, DisconnectReason.forbidden,
                        DisconnectReason.connectionReplaced, DisconnectReason.multideviceMismatch].includes(status)) {
                        const detail = status === DisconnectReason.forbidden
                            ? "WhatsApp refused the connection (403). Check your account and Linked devices."
                            : status === DisconnectReason.connectionReplaced
                                ? "Another WhatsApp connection replaced this session (440)."
                                : `WhatsApp ended the link (status ${status}). Check Linked devices before retrying.`;
                        report(detail);
                        shutdown(1);
                        return;
                    }
                    const delay = status === DisconnectReason.restartRequired ? 0 : reconnectMs;
                    reconnectMs = Math.min(reconnectMs * 2, 30_000);
                    restart = setTimeout(() => {
                        void saves.then(connect).catch(() => {
                            report("The WhatsApp reconnect failed. Restart the bridge.");
                            shutdown(1);
                        });
                    }, delay);
                }
            });
            socket.ev.on("messages.upsert", async event => {
                if (stopped || current !== socket || !ready ||
                    (event.type !== "notify" && event.type !== "append")) return;
                try {
                    if (event.type === "notify") updateInbox(event.messages);
                    const self = ownJids(socket);
                    const known = [...self, ...aliases];
                    const phone = known.find(jid => jid.endsWith("@s.whatsapp.net"));
                    const lid = known.find(jid => jid.endsWith("@lid"));
                    if (phone && !lid) {
                        const mapped = userJid(await socket.signalRepository.lidMapping.getLIDForPN(phone).catch(() => null));
                        if (mapped?.endsWith("@lid") && current === socket) aliases.add(mapped);
                    } else if (lid && !phone) {
                        const mapped = userJid(await socket.signalRepository.lidMapping.getPNForLID(lid).catch(() => null));
                        if (mapped?.endsWith("@s.whatsapp.net") && current === socket) aliases.add(mapped);
                    }
                    if (stopped || current !== socket || !ready) return;
                    await handler(event, new Set([...self, ...aliases]));
                } catch {
                    report("Could not process an incoming self-chat update.");
                }
            });
        }

        connect();
    } catch (error) {
        shutdown(1);
        throw error;
    }
}

main().catch(error => {
    report(error.message);
    process.exitCode = 1;
});

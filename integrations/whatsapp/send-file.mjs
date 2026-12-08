import { userJid } from "./messages.mjs";

const MAX_ATTACHMENT = 8 * 1024 * 1024;

export function decodeFileDelivery(value) {
    if (!value || typeof value.recipient !== "string" ||
        (value.recipient !== "self" && !/^[1-9][0-9]{7,14}$/.test(value.recipient)) ||
        typeof value.filename !== "string" || !value.filename || value.filename.length > 255 ||
        /[\\/:\x00-\x1f\x7f]/.test(value.filename) || typeof value.data !== "string" ||
        value.data.length > Math.ceil(MAX_ATTACHMENT / 3) * 4) {
        throw new Error("Invalid file delivery.");
    }
    const bytes = Buffer.from(value.data, "base64");
    if (!bytes.length || bytes.length > MAX_ATTACHMENT || bytes.toString("base64") !== value.data) {
        throw new Error("Invalid attachment data.");
    }
    return { recipient: value.recipient, filename: value.filename, bytes };
}

export async function deliverWhatsAppFile(socket, delivery, stillConnected, selfJid) {
    const toSelf = delivery.recipient === "self";
    const target = toSelf ? userJid(selfJid) : `${delivery.recipient}@s.whatsapp.net`;
    if (!target) return "The WhatsApp self-chat address could not be verified.";
    if (!toSelf) {
        try {
            const accounts = await socket.onWhatsApp(delivery.recipient);
            if (!accounts?.some(account => account.exists && userJid(account.jid) === target)) {
                return "WhatsApp could not verify that exact recipient number. The file was not sent.";
            }
        } catch {
            return "WhatsApp could not check the recipient number. The file was not sent.";
        }
    }
    if (!stillConnected()) return "WhatsApp disconnected before the file could be sent.";
    try {
        const result = await socket.sendMessage(target, {
            document: delivery.bytes, mimetype: "application/octet-stream", fileName: delivery.filename,
        });
        if (result?.key?.id) {
            if (toSelf) return `Attached ${delivery.filename} here.`;
            return `Submitted ${delivery.filename} to WhatsApp for +${delivery.recipient}.`;
        }
    } catch {
        // Do not retry automatically. The upload may have reached WhatsApp.
    }
    return "Could not verify the attachment send. Check the recipient chat before trying again.";
}

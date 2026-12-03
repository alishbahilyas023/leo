import { createInterface } from "node:readline/promises";

export function normalizePhone(input) {
    const digits = input.trim().replace(/^\+/, "").replace(/[\s()-]/g, "");
    if (!/^[1-9]\d{6,14}$/.test(digits)) {
        throw new Error("Enter your WhatsApp number with its country code, without a leading local zero.");
    }
    return digits;
}

export async function askPhone() {
    if (!process.stdin.isTTY) throw new Error("Run phone-number pairing in an interactive PowerShell window.");
    const reader = createInterface({ input: process.stdin, output: process.stdout });
    try {
        return normalizePhone(await reader.question("WhatsApp number with country code: "));
    } finally {
        reader.close();
    }
}

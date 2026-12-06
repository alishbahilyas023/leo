// A local timestamp drives the desktop badge without exporting any chat content.
import { closeSync, mkdirSync, openSync, utimesSync } from "node:fs";
import { join } from "node:path";

export function beginWhatsAppActivity(localAppData) {
    const directory = join(localAppData, "LEO", "activity");
    const marker = join(directory, "whatsapp.pulse");

    function pulse() {
        try {
            const now = new Date();
            utimesSync(marker, now, now);
        } catch {
            // A missing marker must never interrupt a WhatsApp reply.
        }
    }

    try {
        mkdirSync(directory, { recursive: true });
        closeSync(openSync(marker, "a"));
    } catch {
        return () => {};
    }
    pulse();
    const timer = setInterval(pulse, 500);
    timer.unref();
    return () => {
        clearInterval(timer);
        pulse();
    };
}

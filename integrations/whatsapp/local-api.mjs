// Start a private, authenticated Python webhook as a child of the Node bridge.

import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";
import { createInterface } from "node:readline";
import { BridgeMessageError } from "./messages.mjs";
import { decodeFileDelivery } from "./send-file.mjs";

export async function startWebhook(python, project, onExit) {
    const token = randomBytes(32).toString("hex");
    const child = spawn(python, ["-B", "-u", "-m", "integrations.whatsapp.webhook"], {
        cwd: project,
        env: { ...process.env, LEO_WHATSAPP_TOKEN: token },
        stdio: ["pipe", "pipe", "ignore"],
        windowsHide: true,
    });
    const reader = createInterface({ input: child.stdout });
    let port;
    let startup;
    let closing = false;
    try {
        port = await new Promise((resolve, reject) => {
            startup = setTimeout(() => reject(new Error("LEO’s local webhook did not start.")), 15_000);
            child.once("error", () => reject(new Error("Could not open Python in LEO’s .venv.")));
            child.once("exit", () => {
                if (port && !closing) onExit();
                else reject(new Error("LEO’s webhook exited. Start Ollama and check the local Qwen model."));
            });
            reader.once("line", line => {
                try {
                    const result = JSON.parse(line);
                    if (Number.isInteger(result.port) && result.port > 0 && result.port <= 65535) {
                        resolve(result.port);
                        return;
                    }
                } catch {
                    // A bad startup handshake cannot become a network destination.
                }
                reject(new Error("LEO’s webhook returned an invalid startup handshake."));
            });
        });
    } catch (error) {
        closing = true;
        child.kill();
        throw error;
    } finally {
        clearTimeout(startup);
        reader.close();
    }
    return {
        async ask(kind, value) {
            const voice = kind === "voice";
            const response = await fetch(`http://127.0.0.1:${port}/v1/${voice ? "voice" : "prompt"}`, {
                method: "POST",
                headers: {
                    Authorization: `Bearer ${token}`,
                    "Content-Type": voice ? "audio/ogg" : "application/json",
                },
                body: voice ? value : JSON.stringify({ prompt: value }),
                redirect: "error",
                signal: AbortSignal.timeout(240_000),
            });
            if (!response.ok) {
                await response.body?.cancel();
                if (response.status === 422) {
                    throw new BridgeMessageError("LEO could not transcribe or speak that voice note. Try a short English note.");
                }
                if (response.status === 503) {
                    throw new BridgeMessageError("Local Qwen is unavailable. Open Ollama, then send the message again.");
                }
                throw new BridgeMessageError(`LEO’s webhook returned HTTP ${response.status}.`);
            }
            if (voice) {
                const audio = Buffer.from(await response.arrayBuffer());
                if (audio.subarray(0, 4).toString("ascii") !== "OggS") throw new Error("Invalid audio reply.");
                return audio;
            }
            const { reply, fileDelivery } = await response.json();
            if (fileDelivery !== undefined) return decodeFileDelivery(fileDelivery);
            if (typeof reply !== "string" || !reply.trim()) throw new Error("Invalid text reply.");
            return reply;
        },
        close() {
            closing = true;
            child.stdin.end();
            const deadline = setTimeout(() => child.kill(), 1500);
            deadline.unref();
            child.once("exit", () => clearTimeout(deadline));
        },
    };
}

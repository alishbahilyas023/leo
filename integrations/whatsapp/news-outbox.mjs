// Private local file queue for PSX news, strictly limited to the paired self-chat.
import { mkdir, lstat, readdir, readFile, writeFile, rename } from "node:fs/promises";
import { join } from "node:path";

const ID = /^[a-f0-9]{32}$/;
const requestName = /^([a-f0-9]{32})\.request\.json$/;

async function atomicJson(path, value) {
    const temporary = path + ".tmp";
    await writeFile(temporary, JSON.stringify(value), { mode: 0o600 });
    await rename(temporary, path);
}

export async function createNewsOutbox(root, { journal, isReady, send, report = () => {} }) {
    const directory = join(root, "psx-news");
    await mkdir(directory, { recursive: true });
    const stat = await lstat(directory);
    if (!stat.isDirectory() || stat.isSymbolicLink()) throw new Error("Invalid PSX outbox directory.");
    let active = false;
    let closed = false;
    let timer;

    async function receipt(id, status) {
        await atomicJson(join(directory, id + ".receipt.json"), {
            id, status, completed_at: new Date().toISOString(),
        });
    }

    async function tick() {
        if (active || closed) return;
        active = true;
        try {
            await atomicJson(join(directory, "bridge-status.json"), {
                connected: Boolean(isReady()), updated_at: new Date().toISOString(),
            });
            if (!isReady()) return;
            const entries = await readdir(directory, { withFileTypes: true });
            for (const entry of entries.sort((a, b) => a.name.localeCompare(b.name))) {
                const match = requestName.exec(entry.name);
                if (!entry.isFile() || !match || closed || !isReady()) continue;
                const id = match[1];
                const receiptPath = join(directory, id + ".receipt.json");
                try {
                    await lstat(receiptPath);
                    continue;
                } catch (error) {
                    if (error.code !== "ENOENT") throw error;
                }
                const path = join(directory, entry.name);
                let packet;
                try {
                    const info = await lstat(path);
                    if (!info.isFile() || info.isSymbolicLink() || info.size > 16_384) throw new Error("Invalid packet.");
                    packet = JSON.parse(await readFile(path, "utf8"));
                    if (!ID.test(packet?.id) || packet.id !== id || typeof packet.text !== "string" ||
                        !packet.text.trim() || packet.text.length > 4000 ||
                        Object.keys(packet).some(key => !["id", "text"].includes(key))) throw new Error("Invalid packet.");
                } catch {
                    await receipt(id, "invalid_request");
                    continue;
                }
                const state = journal.startOutbound(id);
                if (state === "sent") {
                    await receipt(id, "sent");
                    continue;
                }
                if (state === "sending") {
                    await receipt(id, "uncertain");
                    continue;
                }
                try {
                    await send(packet.text, journal.replyId("psx-news:" + id));
                    journal.finishOutbound(id);
                    await receipt(id, "sent");
                } catch {
                    // A disconnected socket may have accepted a message before throwing.
                    // Never automatically submit an ambiguous send a second time.
                    await receipt(id, "uncertain");
                    report("A PSX news delivery needs review; automatic duplicate sending was prevented.");
                }
                break; // Pace delivery to one request per polling interval.
            }
        } catch {
            report("Could not process the PSX news outbox.");
        } finally {
            active = false;
        }
    }

    function start() {
        if (timer || closed) return;
        void tick();
        timer = setInterval(() => void tick(), 2000);
        timer.unref();
    }

    return {
        start, tick,
        close() {
            closed = true;
            clearInterval(timer);
        },
    };
}

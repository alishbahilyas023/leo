// Local replay protection. Save hashes and timestamps rather than chat contents.

import { createHmac, randomBytes } from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import { join } from "node:path";

export function openJournal(directory) {
    const lock = new DatabaseSync(join(directory, "bridge-lock.sqlite3"), { timeout: 0 });
    try {
        lock.exec("BEGIN IMMEDIATE");
    } catch (error) {
        lock.close();
        throw new Error("Another LEO WhatsApp bridge is using this account folder.", { cause: error });
    }
    let db;
    try {
        db = new DatabaseSync(join(directory, "bridge-state.sqlite3"));
        db.exec(`
            CREATE TABLE IF NOT EXISTS identity (id INTEGER PRIMARY KEY, secret TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS seen (digest TEXT PRIMARY KEY, claimed_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS psx_outbound (digest TEXT PRIMARY KEY, status TEXT NOT NULL);
        `);
        db.prepare("INSERT OR IGNORE INTO identity VALUES (1, ?)").run(randomBytes(32).toString("hex"));
        const { secret } = db.prepare("SELECT secret FROM identity WHERE id = 1").get();
        const hash = (kind, value = "") => createHmac("sha256", Buffer.from(secret, "hex"))
            .update(kind + ":" + value).digest("hex").toUpperCase();
        const prefix = "3EB0" + hash("leo-outbound").slice(0, 10);
        const claim = db.prepare("INSERT OR IGNORE INTO seen VALUES (?, ?)");
        const expire = db.prepare("DELETE FROM seen WHERE claimed_at < ?");
        const outbound = db.prepare("SELECT status FROM psx_outbound WHERE digest = ?");
        const startOutbound = db.prepare("INSERT OR IGNORE INTO psx_outbound VALUES (?, 'sending')");
        const finishOutbound = db.prepare("UPDATE psx_outbound SET status = 'sent' WHERE digest = ?");
        return {
            isReply: id => id.toUpperCase().startsWith(prefix),
            replyId: id => prefix + hash("reply", id).slice(0, 8),
            claim(id, milliseconds) {
                expire.run(milliseconds - 24 * 60 * 60 * 1000);
                return claim.run(hash("input", id), milliseconds).changes === 1;
            },
            startOutbound(id) {
                const digest = hash("psx-news", id);
                return startOutbound.run(digest).changes === 1 ? "new" : outbound.get(digest).status;
            },
            finishOutbound(id) { finishOutbound.run(hash("psx-news", id)); },
            close() {
                db.close();
                lock.close();
            },
        };
    } catch (error) {
        db?.close();
        lock.close();
        throw error;
    }
}

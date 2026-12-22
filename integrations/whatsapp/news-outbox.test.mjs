import { test } from "node:test";
import assert from "node:assert/strict";
import { mkdtemp, writeFile, readFile, unlink, rm } from "node:fs/promises";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { openJournal } from "./journal.mjs";
import { createNewsOutbox } from "./news-outbox.mjs";

test("PSX outbox delivers once and never accepts a recipient", async () => {
    const root = await mkdtemp(join(tmpdir(), "leo-psx-outbox-"));
    const journal = openJournal(root);
    const sent = [];
    let connected = false;
    const outbox = await createNewsOutbox(root, { journal, isReady: () => connected,
        send: async (text, id) => { sent.push({ text, id }); } });
    const folder = join(root, "psx-news");
    const id = "a".repeat(32);
    const bad = "b".repeat(32);
    try {
        await writeFile(join(folder, id + ".request.json"), JSON.stringify({ id, text: "Fixture news" }));
        await outbox.tick();
        assert.equal(sent.length, 0);
        connected = true;
        await outbox.tick();
        assert.equal(sent.length, 1);
        assert.ok(journal.isReply(sent[0].id));
        assert.equal(JSON.parse(await readFile(join(folder, id + ".receipt.json"), "utf8")).status, "sent");
        await unlink(join(folder, id + ".receipt.json"));
        await outbox.tick();
        assert.equal(sent.length, 1);
        await writeFile(join(folder, bad + ".request.json"), JSON.stringify({ id: bad, text: "Fixture", recipient: "other" }));
        await outbox.tick();
        assert.equal(JSON.parse(await readFile(join(folder, bad + ".receipt.json"), "utf8")).status, "invalid_request");
        assert.equal(sent.length, 1);
    } finally {
        outbox.close();
        journal.close();
        await rm(root, { recursive: true, force: true });
    }
});

test("ambiguous delivery is not repeated", async () => {
    const root = await mkdtemp(join(tmpdir(), "leo-psx-outbox-"));
    const journal = openJournal(root);
    let attempts = 0;
    const outbox = await createNewsOutbox(root, { journal, isReady: () => true,
        send: async () => { attempts++; throw new Error("simulated disconnect"); } });
    const id = "c".repeat(32);
    const folder = join(root, "psx-news");
    try {
        await writeFile(join(folder, id + ".request.json"), JSON.stringify({ id, text: "Fixture" }));
        await outbox.tick();
        assert.equal(JSON.parse(await readFile(join(folder, id + ".receipt.json"), "utf8")).status, "uncertain");
        await unlink(join(folder, id + ".receipt.json"));
        await outbox.tick();
        assert.equal(attempts, 1);
    } finally {
        outbox.close();
        journal.close();
        await rm(root, { recursive: true, force: true });
    }
});

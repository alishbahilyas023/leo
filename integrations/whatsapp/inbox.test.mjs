import test from "node:test";
import assert from "node:assert/strict";
import { inboxPreview } from "./inbox.mjs";

test("only incoming chat messages produce bounded previews", () => {
    const key = {id:"123", remoteJid:"123@s.whatsapp.net", fromMe:false};
    const message = {conversation:"a".repeat(500)};
    assert.equal(inboxPreview({key, message}).text.length, 240);
    assert.equal(inboxPreview({key:{...key, fromMe:true}, message}), undefined);
    assert.equal(inboxPreview({key, message:{viewOnceMessage:{}}}), undefined);
    assert.equal(inboxPreview({key:{...key, remoteJid:"status@broadcast"}, message}), undefined);
});

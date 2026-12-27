import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { createHttpServices } from "../src/http.ts";
import { observeWorkspace } from "../src/repository.ts";

function harness(t) {
  const services = createHttpServices();
  const changes = [], calls = [], replies = [];
  const unsubscribe = services.tracker.subscribe((event) => changes.push(event));
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(options.headers["X-Tracker"], "local");
    calls.push({ url, ...options });
    const reply = replies.shift();
    assert.ok(reply, "Unexpected request " + url);
    return reply;
  });
  function respond(value, status = 200, headers = {}) {
    replies.push(Response.json(value, { status, headers }));
  }
  return { ...services, changes, calls, unsubscribe, respond };
}

test("HTTP snapshots, draft creation, optimistic editing and completion", async (t) => {
  const { tracker, changes, calls, unsubscribe, respond } = harness(t);
  const draft = { id: "a", paper: "p", status: "Draft", earned: 0, maximum: 10 };
  const completed = { ...draft, status: "Completed", earned: 7 };
  respond({ attempts: [] });
  assert.deepEqual(await tracker.loadState(), { attempts: [] });
  respond(draft);
  await tracker.saveRecord("attempts", draft, null);
  respond(completed, 200, { "X-Tracker-Revision": "epoch.2" });
  await tracker.saveRecord("attempts", completed, draft);
  assert.equal(calls[0].url, "/api/state");
  assert.equal(calls[1].url, "/api/records/attempts/a");
  assert.equal(calls[1].method, "PUT");
  assert.equal(calls[1].headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(calls[1].body), { ...draft, _previous: null });
  assert.deepEqual(JSON.parse(calls[2].body), { ...completed, _previous: draft });
  assert.deepEqual(changes, [draft, completed].map(item => ({ type: "saved", table: "attempts", item })));
  respond({ detail: "stale" }, 409);
  await assert.rejects(tracker.saveRecord("attempts", draft, draft), /stale/);
  assert.equal(changes.length, 2);
  unsubscribe();
  respond({ deleted: true });
  await tracker.deleteRecord("attempts", "a");
  assert.equal(calls[4].url, "/api/records/attempts/a?confirm=true&revision=epoch.2");
  assert.equal(calls[4].method, "DELETE");
  assert.equal(changes.length, 2);
});

test("paper deletion preview, stale rejection and reviewed revision", async (t) => {
  const { tracker, calls, changes, respond } = harness(t);
  const impact = { drafts: 1, revision: "x+y" };
  respond(impact);
  assert.deepEqual(await tracker.previewPaperDeletion("p"), impact);
  assert.equal(calls[0].url, "/api/papers/p/deletion");
  respond({ detail: "changed" }, 409);
  await assert.rejects(tracker.deletePaper("p", "old"), /changed/);
  assert.deepEqual(changes, []);
  respond({ deleted: true });
  await tracker.deletePaper("p", impact.revision);
  assert.equal(calls[2].method, "DELETE");
  assert.equal(calls[2].url, "/api/papers/p?revision=x%2By");
  assert.deepEqual(changes, [{ type: "refresh" }]);
});

test("PDF upload preserves bytes and encodes filename, download and confirmed removal", async (t) => {
  const { attachments, tracker, calls, changes, respond } = harness(t);
  const pdf = new File(["%PDF-test"], "test & example.pdf");
  respond({ id: "a" });
  await attachments.upload("p", "Mark scheme", pdf);
  assert.equal(calls[0].url, "/api/pdf/p?name=test+%26+example.pdf&role=Mark+scheme");
  assert.equal(calls[0].body, pdf);
  assert.equal(calls[0].method, "POST");
  assert.equal(attachments.downloadUrl("a"), "/api/pdf/a");
  await assert.rejects(attachments.remove("a"), /Reload/);
  respond({ attachments: [{ id: "a" }], _deleteVersions: { "attachments/a": "epoch.1" } });
  await tracker.loadState();
  respond({ deleted: true });
  await attachments.remove("a");
  assert.equal(calls[2].url, "/api/records/attachments/a?confirm=true&revision=epoch.1");
  assert.equal(calls[2].method, "DELETE");
  assert.equal(changes.length, 2);
});

for (const format of ["csv", "thresholds", "json"]) {
  test(format + " preview, conflict and import", async (t) => {
    const { transfer, calls, changes, respond } = harness(t);
    if (format !== "thresholds")
      assert.equal(transfer.exportUrl(format), "/api/export/" + format);
    const file = new File(["fixture"], "import");
    const stats = format === "json" ? { records: 3, attachments: 1 } : { added: 2, skipped: 1 };
    respond(stats);
    assert.deepEqual(await transfer.previewImport(format, file), stats);
    assert.equal(calls[0].url, "/api/import/" + format + "?apply=false");
    respond({ detail: "conflict" }, 422);
    await assert.rejects(transfer.applyImport(format, file), /conflict/);
    assert.deepEqual(changes, []);
    respond(stats);
    assert.deepEqual(await transfer.applyImport(format, file), stats);
    assert.equal(calls[2].url, "/api/import/" + format + "?apply=true");
    assert.ok(calls.every(c => c.body === file && c.method === "POST"));
    assert.equal(changes.length, 1);
  });
}

test("lookup distinguishes unavailable results from stored thresholds and preserves opt-in", async (t) => {
  const { thresholds, calls, changes, respond } = harness(t);
  const storage = new Map();
  const original = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: {
    getItem: key => storage.get(key), setItem: (key, value) => storage.set(key, value),
  }});
  t.after(() => {
    if (original) Object.defineProperty(globalThis, "localStorage", original);
    else delete globalThis.localStorage;
  });
  assert.equal(thresholds.automatic(), false);
  thresholds.setAutomatic(true);
  assert.equal(storage.get("cie-automatic-thresholds"), "true");
  assert.equal(createHttpServices().thresholds.automatic(), true);
  for (const status of ["unavailable", "review", "network"]) {
    respond({ status });
    assert.equal((await thresholds.lookup("p")).status, status);
  }
  assert.equal(changes.length, 0);
  for (const status of ["existing", "cached", "fetched"]) {
    respond({ status, threshold: { paper: "p" } });
    assert.equal((await thresholds.lookup("p")).threshold.paper, "p");
  }
  assert.equal(changes.length, 3);
  assert.ok(calls.every(c => c.url === "/api/papers/p/thresholds/fetch" && c.method === "POST"));
});

test("workspace ignores stale reads and failures, preserves saves and detaches on disposal", async () => {
  let notify;
  const reads = [], frames = [], errors = [];
  const observer = observeWorkspace({
    subscribe(fn) { notify = fn; return () => { notify = null; }; },
    loadState() {
      assert.ok(notify);
      const next = Promise.withResolvers();
      reads.push(next);
      return next.promise;
    },
  }, state => frames.push(state), error => errors.push(error?.message));
  const flush = () => new Promise(resolve => setImmediate(resolve));
  reads[0].resolve({ attempts: [] });
  await flush();
  notify({ type: "refresh" });
  for (const earned of [0, 3])
    notify({ type: "saved", table: "attempts", item: { id: "a", earned } });
  assert.deepEqual(frames.at(-1).attempts, [{ id: "a", earned: 3 }]);
  reads[3].resolve({ attempts: [{ id: "a", earned: 3 }], topics: [1] });
  await flush();
  reads[2].reject(Error("obsolete"));
  reads[1].resolve({ attempts: [] });
  await flush();
  assert.deepEqual(frames.at(-1).topics, [1]);
  assert.ok(errors.every(e => !e));
  notify({ type: "refresh" });
  reads[4].reject(Error("offline"));
  await flush();
  assert.equal(errors.at(-1), "offline");
  void observer.refresh();
  observer.dispose();
  reads[5].resolve({});
  await flush();
  assert.equal(notify, null);
  assert.equal(frames.length, 4);
});

test("only the desktop adapter may construct API paths or perform HTTP", () => {
  for (const path of readdirSync("src", { recursive: true })) {
    if (!/\.tsx?$/.test(path) || path === "http.ts") continue;
    const source = readFileSync("src/" + path, "utf8");
    assert.doesNotMatch(source, /\/api\b|\bfetch\s*\(|\bXMLHttpRequest\b/, path);
    if (path !== "main.tsx") assert.doesNotMatch(source, /from ["']\.\/http["']/, path);
  }
});

test("a delayed PUT cannot resurrect a deleted draft", async (t) => {
  const { tracker } = createHttpServices();
  const delayed = Promise.withResolvers();
  t.mock.method(globalThis, "fetch", async (_, options) =>
    options.method === "PUT"
      ? delayed.promise
      : options.method === "DELETE"
        ? Response.json({ deleted: true })
        : Response.json({ attempts: [], _deleteVersions: { "attempts/a": "epoch.1" } }),
  );
  const events = [];
  tracker.subscribe(change => events.push(change));
  const draft = { id: "a", status: "Draft" };
  await tracker.loadState();
  const pending = tracker.saveRecord("attempts", draft, null);
  await tracker.deleteRecord("attempts", "a");
  delayed.resolve(Response.json(draft));
  await pending;
  assert.deepEqual(events, [{ type: "refresh" }, { type: "refresh" }]);
});

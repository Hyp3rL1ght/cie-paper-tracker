import test from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { createAndroidServices } from "../src/android.ts";
import { priorities, result, summary } from "../src/data.ts";
import { observeWorkspace } from "../src/repository.ts";

const tables =
  JSON.parse(readFileSync("tests/fixtures/standalone.json")).tables;
const snapshot = (generation = 1) => ({
  generation,
  activation: "original",
  tables: structuredClone(tables),
  versions: Object.entries(tables).flatMap(([table, docs]) =>
    docs.map(({ id }) => ({ table, id, revision: generation }))
  ),
});
function mock(run) {
  globalThis.window = new EventTarget();
  let notify, replacements = 0;
  const api = createAndroidServices({
    run,
    addListener: async (name, listener) => {
      assert.equal(name, "committed");
      notify = listener;
    },
  }, () => replacements++);
  return { ...api, notify, replacements: () => replacements };
}
const flush = () => new Promise((r) => setImmediate(r));
test("shared fixture matches desktop grading, draft exclusion and partial coverage", () => {
  assert.deepEqual(summary(tables.attempts, tables), {
    count: 2,
    pct: 60,
    grade: "C",
    known: 2,
  });
  assert.equal(priorities(tables.attempts, tables)[0].lost, 2);
  assert.equal(result(tables.attempts[2], tables).grade, null);
});
test("a restore retires all old editor closures and delayed save responses", async () => {
  const pending = Promise.withResolvers();
  const calls = [];
  const svc = mock(async (request) => {
    calls.push(request);
    if (request.action === "load") return snapshot();
    assert.equal(request.activation, "original");
    if (request.action === "save") return pending.promise;
    if (request.action === "apply") {
      return { generation: 3, activation: "replacement", changed: true };
    }
  });
  const events = [];
  svc.tracker.subscribe((change) => events.push(change));
  const a = (await svc.tracker.loadState()).attempts[0];
  const save = svc.tracker.saveRecord("attempts", { ...a, earned: 3 }, a);
  assert.equal(calls[1].revision, 1);
  await svc.local.apply("reviewed");
  pending.resolve({ ...snapshot(2), changed: true, revision: 2 });
  await assert.rejects(save);
  await assert.rejects(svc.tracker.saveRecord("attempts", a, null));
  await assert.rejects(svc.tracker.deleteRecord("attempts", a.id));
  await assert.rejects(svc.tracker.deletePaper("id", "token"));
  assert.equal(calls.length, 3);
  assert.equal(svc.replacements(), 1);
  assert.deepEqual(events, []);
});
test("resume reloads missed generations and preserves original editor revision", async () => {
  let current = snapshot(), request;
  const svc = mock(async (r) => {
    if (r.action === "load") return current;
    request = r;
    throw Error("stale");
  });
  const frames = [];
  const view = observeWorkspace(
    svc.tracker,
    (d) => frames.push(d),
    (e) => assert.equal(e, null),
  );
  await flush();
  const a = frames[0].attempts[0];
  current = snapshot(4);
  window.dispatchEvent(new Event("trackerResume"));
  await flush();
  assert.equal(svc.local.changed(a, frames[1].attempts[0]), true);
  await assert.rejects(svc.tracker.saveRecord("attempts", a, a), /stale/);
  assert.equal(request.revision, 1);
  svc.notify(snapshot(2));
  await flush();
  assert.equal(frames.length, 2);
  view.dispose();
  window.dispatchEvent(new Event("trackerResume"));
  await flush();
  assert.equal(frames.length, 2);
});
test("failed native save can retry with same previous revision", async () => {
  let count = 0;
  const svc = mock(async (r) => {
    if (r.action === "load") return snapshot();
    assert.equal(r.revision, 1);
    if (!count++) throw Error("disk full");
    return { ...snapshot(2), changed: true, revision: 2, item: r.item };
  });
  const a = (await svc.tracker.loadState()).attempts[0];
  const events = [];
  svc.tracker.subscribe((e) => events.push(e));
  await assert.rejects(svc.tracker.saveRecord("attempts", a, a), /disk full/);
  assert.equal(events.length, 0);
  await svc.tracker.saveRecord("attempts", a, a);
  assert.deepEqual(events, [{ type: "saved", table: "attempts", item: a }]);
});
test("native module and bridge stay offline and scoped", () => {
  assert.doesNotMatch(
    readFileSync("android/app/src/main/AndroidManifest.xml", "utf8"),
    /INTERNET|READ_EXTERNAL_STORAGE|WRITE_EXTERNAL_STORAGE/,
  );
  assert.equal(
    JSON.parse(readFileSync("capacitor.config.json")).server,
    undefined,
  );
  for (
    const root of ["android/app/src/main/java", "android/tracker/src/main/java"]
  ) {
    for (
      const path of readdirSync(root, { recursive: true }).filter((p) =>
        p.endsWith(".java")
      )
    ) {
      const source = readFileSync(root + "/" + path, "utf8");
      assert.doesNotMatch(
        source,
        /java\.net\.|okhttp|HttpClient|\/api\/|WorkManager/,
      );
      if (path.endsWith("Plugin.java")) {
        assert.doesNotMatch(source, /\.prepare\(|getString\("(sql|path|url)"/);
      }
    }
  }
  for (
    const file of readdirSync("src").filter((p) =>
      p.endsWith("tsx") && p !== "main.tsx"
    )
  ) {
    assert.doesNotMatch(
      readFileSync("src/" + file, "utf8"),
      /registerPlugin|@capacitor/,
    );
  }
});
for (const eventFirst of [true, false]) {
  test(
    "draft acknowledgements without reload, notification first = " + eventFirst,
    async () => {
      let generation = 1, loads = 0;
      const svc = mock(async (r) => {
        if (r.action === "load") {
          loads++;
          return snapshot();
        }
        assert.equal(r.revision, generation);
        const revision = ++generation;
        const result = {
          activation: "original",
          changed: true,
          generation,
          revision,
          item: structuredClone(r.item),
        };
        if (eventFirst) svc.notify(result);
        else setImmediate(() => svc.notify(result));
        return result;
      });
      let state, submitted;
      const observer = observeWorkspace(svc.tracker, (d) => {
        state = d;
        if (submitted) {
          assert.equal(svc.local.changed(submitted, d.attempts[2]), false);
        }
      }, (e) => assert.equal(e, null));
      await flush();
      let previous = state.attempts[2];
      for (const earned of [1, 2, null, 0, null, 1]) {
        submitted = { ...previous, earned };
        await svc.tracker.saveRecord("attempts", submitted, previous);
        await flush();
        assert.equal(state.attempts[2].earned, earned);
        previous = submitted;
      }
      assert.equal(loads, 1);
      observer.dispose();
    },
  );
}
test("a newer external commit during a delayed draft save forces reconciliation", async () => {
  const pending = Promise.withResolvers();
  const svc = mock(async (r) =>
    r.action === "load" ? snapshot() : pending.promise
  );
  const events = [];
  svc.tracker.subscribe((e) => events.push(e));
  const a = (await svc.tracker.loadState()).attempts[2];
  const draft = { ...a, earned: 1 };
  const saving = svc.tracker.saveRecord("attempts", draft, a);
  svc.notify(snapshot(3));
  pending.resolve({ ...snapshot(2), item: draft, revision: 2, changed: true });
  await saving;
  assert.deepEqual(events, [{ type: "refresh" }]);
});

test("pairing never refreshes the editor and activation retires the adapter", async () => {
  const calls = [];
  let retired = 0;
  const service = createAndroidServices({
    run: async () => snapshot(),
    addListener: async () => ({ remove() {} }),
  }, () => retired++, {
    run: async request => {
      assert.equal(request.activation, "original");
      return { replaced: request.action === "activate" };
    },
  });
  await service.tracker.loadState();
  service.tracker.subscribe(c => calls.push(c));
  for (const action of ["inspect","check","confirm","preview","unpair"]) {
    await service.pairing({ action });
  }
  assert.deepEqual(calls, []);
  assert.equal(retired, 0);
  await service.pairing({ action: "activate" });
  assert.equal(retired, 1);
  await assert.rejects(service.pairing({ action: "inspect" }));
});

test("pairing transport stays scoped to the test build", () => {
  const root = "android/app/src/pairing/";
  const java = root + "java/org/ciepapertracker/dev/";
  const manifest = readFileSync(root + "AndroidManifest.xml","utf8");
  assert.deepEqual(manifest.match(/android\.permission\.\w+/g),["android.permission.INTERNET"]);
  const config = JSON.parse(readFileSync("capacitor.config.json","utf8"));
  assert.equal(config.plugins.CapacitorHttp.disabled,true);
  const source = readFileSync(java+"Transport.java","utf8");
  assert.match(source,/setInstanceFollowRedirects\(false\)/);
  assert.doesNotMatch(source,/setHostnameVerifier|setSSLSocketFactory|\/push|\/changes|\/ack/);
  assert.match(readFileSync(java+"Vault.java","utf8"),/AndroidKeyStore/);
});

test("loading, resuming and saving never start a manual exchange", async () => {
  globalThis.window = new EventTarget();
  const pairing = [];
  const svc = createAndroidServices({
    run: async (r) => r.action === "load" ? snapshot() : {
      ...snapshot(2), item: r.item, revision: 2, changed: true,
    },
    addListener: async () => ({ remove() {} }),
  }, () => {}, {
    run: async (r) => {
      assert.equal(r.activation, "original");
      pairing.push(r.action);
      return {};
    },
  });
  const previous = (await svc.tracker.loadState()).attempts[2];
  const changes = [];
  const unsubscribe = svc.tracker.subscribe(c => changes.push(c));
  window.dispatchEvent(new Event("trackerResume"));
  await svc.tracker.saveRecord("attempts", { ...previous, earned: 1 }, previous);
  await svc.pairing({ action: "inspect" });
  assert.deepEqual(pairing, ["inspect"]);
  assert.ok(changes.some(c => c.type === "refresh"));
  await svc.pairing({ action: "sync" });
  await svc.pairing({ action: "cancel-sync" });
  assert.deepEqual(pairing, ["inspect", "sync", "cancel-sync"]);
  unsubscribe();
});

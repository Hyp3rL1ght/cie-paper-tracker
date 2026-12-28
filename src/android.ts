import { withSavedRecord } from "./repository.ts";
import type { DB, Entity, Table } from "./data";
import type { Change, Impact, Services } from "./repository";

type Version = { table: Table; id: string; revision: number };
type Result = {
  activation: string;
  generation: number;
  changed: boolean;
  tables: DB;
  versions: Version[];
  impact: Impact;
  item: Entity;
  revision: number;
  token: string;
  points: string[];
  added: number;
  skipped: number;
  records: string;
  pending: string;
  replacing: string;
  replacingPending: string;
};
export interface NativeStore {
  run(request: Record<string, unknown>): Promise<Result>;
  addListener(
    name: string,
    fn: (r: Result) => void,
  ): Promise<{ remove(): Promise<void> }>;
}

// One adapter belongs to exactly one activation. Even restoring an identical
// backup creates a new activation, so old closures can never acquire its token.
export function createAndroidServices(
  native: NativeStore,
  replace: () => void,
  pairing?: {run(request: Record<string, unknown>): Promise<import("./repository").PairInfo>},
): Services {
  const listeners = new Set<(c: Change) => void>();
  const versions = new WeakMap<Entity, number>();
  let activation = "", generation = -1, notified = -1, invalid = false;
  let state: DB;
  let saving = 0;
  let deferred: Result | undefined;
  function invalidate() {
    if (!invalid) {
      invalid = true;
      listeners.clear();
      replace();
    }
  }
  function publish(change: Change = { type: "refresh" }) {
    if (!invalid) { for (const fn of listeners) fn(change); }
  }
  function observe(r: Result) {
    if (invalid || r.generation <= notified) return;
    // Native commit events can arrive before the corresponding promise.
    // Keep the highest watermark until the canonical save result is known.
    if (saving && activation === r.activation) {
      if (!deferred || deferred.generation < r.generation) deferred = r;
      return;
    }
    notified = r.generation;
    if (!activation) return;
    if (activation !== r.activation) invalidate();
    else if (r.generation > generation) publish();
  }
  const ready = native.addListener("committed", observe);
  function check() {
    if (invalid || !activation) {
      throw Error("Workspace unavailable. Reload to continue.");
    }
  }
  async function call(action: string, args: Record<string, unknown> = {}) {
    check();
    const r = await native.run({ action, activation, ...args });
    check();
    if (r.activation && r.activation !== activation) {
      invalidate();
      if (action !== "apply") throw Error("Workspace replaced");
    } else if (r.changed && action !== "save") observe(r);
    return r;
  }
  function revision(previous: Entity | null) {
    if (!previous) return 0;
    const rev = versions.get(previous);
    if (!rev) throw Error("Review the current record before editing.");
    return rev;
  }
  const unsupported = (): never => {
    throw Error("Unavailable in the offline tracker");
  };
  return {
    pairing: pairing ? async request => {
      await ready;
      check();
      const result = await pairing.run({...request, activation});
      check();
      if (result.replaced) invalidate();
      return result;
    } : undefined,
    tracker: {
      async loadState() {
        await ready;
        for (;;) {
          if (invalid) throw Error("Workspace replaced");
          const r = await native.run({ action: "load" });
          if (invalid || (activation && activation !== r.activation)) {
            invalidate();
            throw Error("Workspace replaced");
          }
          if (r.generation < Math.max(generation, notified)) continue;
          activation = r.activation;
          generation = r.generation;
          const index = new Map(
            r.versions.map((v) => [v.table + v.id, v.revision]),
          );
          state = r.tables;
          for (const t of Object.keys(state) as Table[]) {
            for (const item of state[t]) {
              versions.set(item, index.get(t + item.id)!);
            }
          }
          return state;
        }
      },
      subscribe(fn) {
        listeners.add(fn);
        const resume = () => publish();
        window.addEventListener("trackerResume", resume);
        return () => {
          listeners.delete(fn);
          window.removeEventListener("trackerResume", resume);
        };
      },
      async saveRecord(table, item, previous) {
        saving++;
        try {
          const r = await call("save", {
            table,
            id: item.id,
            item,
            previous,
            revision: revision(previous),
          });
          versions.set(item, r.revision);
          // A full snapshot may already include this write. Never patch a
          // newer snapshot or skip a generation belonging to another writer.
          if (r.generation <= generation) return;
          if (
            !r.changed || r.generation !== generation + 1 ||
            r.generation < Math.max(notified, deferred?.generation ?? -1)
          ) {
            observe(r);
            return;
          }
          versions.set(r.item, r.revision);
          generation = notified = r.generation;
          state = withSavedRecord(state, table, r.item);
          publish({ type: "saved", table, item: r.item });
        } finally {
          if (!--saving && deferred) {
            const event = deferred;
            deferred = undefined;
            observe(event);
          }
        }
      },
      async deleteRecord(table, id) {
        const previous = state[table].find((x) => x.id === id) ?? null;
        await call("delete", {
          table,
          id,
          previous,
          revision: revision(previous),
        });
      },
      async previewPaperDeletion(id) {
        return (await call("impact", { id })).impact;
      },
      async deletePaper(id, revision) {
        await call("cascade", { id, revision });
      },
    },
    local: {
      async cancel() {
        await call("cancel");
      },
      async saveWithComponent(component, item, previous) {
        await call("save", {
          table: "papers",
          id: item.id,
          item,
          component,
          previous,
          revision: revision(previous),
        });
      },
      changed(base, current) {
        return !current || versions.get(base) !== versions.get(current);
      },
      async export(format) {
        await call("export", { format });
      },
      async points() {
        return (await call("points")).points;
      },
      async preview(format, name) {
        const r = await call(name ? "point" : "preview", { format, name });
        const summary = r.records !== undefined
          ? `Restore ${r.records} records and ${r.pending} pending operations. This replaces ${r.replacing} records and ${r.replacingPending} pending operations. A private recovery copy will be saved first.`
          : `Add ${r.added} records · Skip ${r.skipped} identical records`;
        return { summary, token: r.token };
      },
      async apply(token) {
        await call("apply", { token });
      },
    },
    attachments: {
      upload: unsupported,
      downloadUrl: unsupported,
      remove: unsupported,
    },
    transfer: {
      exportUrl: unsupported,
      previewImport: unsupported,
      applyImport: unsupported,
    },
    thresholds: {
      automatic: () => false,
      setAutomatic: unsupported,
      lookup: unsupported,
    },
  };
}

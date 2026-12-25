import type { DB, Entity, Table } from "./data";
import type { Change, Impact, ImportFormat, Lookup, Services } from "./repository";

const root = "/api/";
const preference = "cie-automatic-thresholds";

async function api<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(root + url, {
    ...options,
    headers: { "X-Tracker": "local", ...options?.headers },
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw Error(data?.detail || "Request failed (" + response.status + ")");
  if (!data) throw Error("Invalid response from tracker");
  return data;
}

export function createHttpServices(): Services {
  const listeners = new Set<(change: Change) => void>();
  let published = 0;
  function publish(change: Change = { type: "refresh" }) {
    published++;
    for (const listener of listeners) listener(change);
  }
  async function remove(table: Table, id: string) {
    await api(`records/${table}/${id}?confirm=true`, { method: "DELETE" });
    publish();
  }
  function ingest(format: ImportFormat, file: File, apply: boolean) {
    return api<Record<string, number>>(`import/${format}?apply=${apply}`, {
      method: "POST",
      body: file,
    });
  }
  return {
    pairing: typeof location !== "undefined" && location.hostname === "127.0.0.1" && location.search === "?pairing"
      ? request => api("pairing-admin", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify(request),
        }) : undefined,
    tracker: {
      loadState: () => api<DB>("state"),
      subscribe(listener) {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      async saveRecord(table, record, previous) {
        const before = published;
        const item = await api<Entity>(`records/${table}/${record.id}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...record, _previous: previous }),
        });
        // Response order can differ from commit order. A late PUT must
        // never reinsert a record removed by an overlapping delete or restore.
        if (published === before) publish({ type: "saved", table, item });
        else publish();
      },
      deleteRecord: remove,
      previewPaperDeletion: (id) => api<Impact>(`papers/${id}/deletion`),
      async deletePaper(id, revision) {
        await api(`papers/${id}?${new URLSearchParams({ revision })}`, {
          method: "DELETE",
        });
        publish();
      },
    },
    attachments: {
      async upload(paper, role, file) {
        const query = new URLSearchParams({ name: file.name, role });
        await api(`pdf/${paper}?${query}`, { method: "POST", body: file });
        publish();
      },
      downloadUrl: (id) => root + "pdf/" + id,
      remove: (id) => remove("attachments", id),
    },
    transfer: {
      exportUrl: (format) => root + "export/" + format,
      previewImport: (format, file) => ingest(format, file, false),
      async applyImport(format, file) {
        const stats = await ingest(format, file, true);
        publish();
        return stats;
      },
    },
    thresholds: {
      automatic: () => localStorage.getItem(preference) === "true",
      setAutomatic: (enabled) => localStorage.setItem(preference, String(enabled)),
      async lookup(paper) {
        const result = await api<Lookup>(`papers/${paper}/thresholds/fetch`, {
          method: "POST",
        });
        // Re-read even a cached result: the server may have a newer set.
        if (result.threshold) publish();
        return result;
      },
    },
  };
}

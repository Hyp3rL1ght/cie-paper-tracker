import type { DB, Entity, Table } from "./data";
import type { Change, Impact, ImportFormat, Lookup, Services, SyllabusService } from "./repository";

const root = "/api/";
const preference = "cie-automatic-thresholds";

async function api<T>(
  url: string, options?: RequestInit, onSuccess?: (headers: Headers) => void,
): Promise<T> {
  const response = await fetch(root + url, {
    ...options,
    headers: { "X-Tracker": "local", ...options?.headers },
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw Error(typeof data?.detail === "string" ? data.detail : "Request failed (" + response.status + ")");
  if (!data) throw Error("Invalid response from tracker");
  onSuccess?.(response.headers);
  return data;
}

export function createHttpServices(): Services {
  const listeners = new Set<(change: Change) => void>();
  let published = 0;
  let snapshotRequest = 0;
  let versions: Record<string, string> = {};
  async function loadState() {
    const request = ++snapshotRequest;
    const before = published;
    const { _deleteVersions, ...state } =
      await api<DB & { _deleteVersions: Record<string, string> }>("state");
    if (request === snapshotRequest && before === published) versions = _deleteVersions ?? {};
    return state;
  }
  function publish(change: Change = { type: "refresh" }) {
    published++;
    if (change.type === "refresh") versions = {};
    for (const listener of listeners) listener(change);
  }
  async function remove(table: Table, id: string) {
    const path = `${table}/${id}`;
    const revision = versions[path];
    if (!revision) throw Error("Reload the record before deleting.");
    const query = new URLSearchParams({ confirm: "true", revision });
    await api(`records/${path}?${query}`, { method: "DELETE" });
    publish();
  }
  function ingest(format: ImportFormat, file: File, apply: boolean) {
    return api<Record<string, number>>(`import/${format}?apply=${apply}`, {
      method: "POST",
      body: file,
    });
  }
  async function setup(action: "skip" | "finish", body: object) {
    await api(`onboarding/${action}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    publish();
  }
  return {
    async saveAppearance(mode) {
      await api("appearance", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode }),
      });
    },
    async renameWorkspace(epoch, name) {
      await api("workspace/name", {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ epoch, name }),
      });
      publish();
    },
    onboarding: {
      options: () => api("onboarding"),
      skip: epoch => setup("skip", { epoch }),
      finish: (epoch, subjects) => setup("finish", { epoch, subjects }),
    },
    syllabus: {
      options: () => api<Awaited<ReturnType<SyllabusService["options"]>>>("syllabus"),
      preview: (subject, selection) => api(`syllabus/${subject}/preview`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(selection),
      }),
      async apply(subject, selection) {
        const stats = await api<Awaited<ReturnType<SyllabusService["apply"]>>>(`syllabus/${subject}/apply`, {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(selection),
        });
        publish();
        return stats;
      },
      async setPractical(subject, epoch, enabled) {
        await api(`subjects/${subject}/practical`, {
          method: "PUT", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ epoch, enabled }),
        });
        publish();
      },
      forPaper: paper => api(`syllabus/papers/${paper}`),
    },
    pairing: typeof location !== "undefined" && location.hostname === "127.0.0.1" && location.search === "?pairing"
      ? request => api("pairing-admin", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify(request),
        }) : undefined,
    tracker: {
      loadState,
      subscribe(listener) {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
      async saveRecord(table, record, previous) {
        const before = published;
        let revision: string | null = null;
        const path = `${table}/${record.id}`;
        const item = await api<Entity>(`records/${path}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...record, _previous: previous }),
        }, headers => { revision = headers.get("X-Tracker-Revision"); });
        // Response order can differ from commit order. A late PUT must
        // never reinsert a record removed by an overlapping delete or restore.
        if (published === before) {
          if (revision) versions[path] = revision;
          else delete versions[path];
          publish({ type: "saved", table, item });
        } else publish();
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

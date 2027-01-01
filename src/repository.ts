import type { DB, Entity, Table, Threshold } from "./data";

export type Impact = {
  revision: string;
  completed: number;
  drafts: number;
  questions: number;
  mistakes: number;
  attachments: number;
  thresholds: number;
};

export type Lookup = {
  status:
    | "fetched"
    | "cached"
    | "existing"
    | "review"
    | "network"
    | "unavailable"
    | "changed";
  message?: string;
  source?: string;
  threshold?: Threshold;
};

export type ImportFormat = "csv" | "thresholds" | "json";
type Stats = Record<string, number>;

// Ordinary saves include the canonical document. Bulk or dependent changes
// invalidate the snapshot, so subscribers can read the entire committed result.
export type Change =
  | { type: "saved"; table: Table; item: Entity }
  | { type: "refresh" };

export interface TrackerRepository {
  loadState(): Promise<DB>;
  saveRecord(table: Table, item: Entity, previous: Entity | null): Promise<void>;
  deleteRecord(
    table: Exclude<Table, "papers" | "attachments">,
    id: string,
  ): Promise<void>;
  previewPaperDeletion(id: string): Promise<Impact>;
  deletePaper(id: string, revision: string): Promise<void>;
  subscribe(listener: (change: Change) => void): () => void;
}

export interface AttachmentService {
  upload(paper: string, role: string, file: File): Promise<void>;
  downloadUrl(id: string): string;
  remove(id: string): Promise<void>;
}

export interface TransferService {
  exportUrl(format: "csv" | "json"): string;
  previewImport(format: ImportFormat, file: File): Promise<Stats>;
  applyImport(format: ImportFormat, file: File): Promise<Stats>;
}

export interface ThresholdService {
  automatic(): boolean;
  setAutomatic(enabled: boolean): void;
  lookup(paper: string): Promise<Lookup>;
}

export type SyllabusSelection = { year: number; stage: "AS" | "A2" | "A"; papers: number[] };
export type SyllabusPlan = {
  revision: string;
  rows: { node: string; label: string; component?: number; action: "add" | "link" | "present" | "review"; candidates?: DB["topics"] }[];
};
export type SyllabusTopics = {
  managed: string[];
  eligible: { id: string; label: string; parent: string | null; parentLabel: string | null; key: string }[];
};
export interface SyllabusService {
  options(): Promise<{
    names: Record<string, string>;
    subjects: Record<string, {
      years: number[];
      edition: string;
      routes: Partial<Record<SyllabusSelection["stage"], number[][]>>;
      sources: { url: string; update: string | null; revision: number; years: number[] }[];
    }[]>;
    selections: (SyllabusSelection & { subject: string; edition: string })[];
    assessments: Record<string, {
      papers: Record<string, { title: string; maximum: number; asWeight: number | null; aLevelWeight: number; variants: number[] }>;
      variantReferenceYear: number;
      sessionComponents: Record<string, string[]>;
    }>;
  }>;
  preview(subject: string, selection: SyllabusSelection): Promise<SyllabusPlan>;
  apply(subject: string, selection: SyllabusSelection & { revision: string; choices: Record<string, string>; addComponents?: boolean }): Promise<{ added: number; linked: number; unresolved: number; componentsAdded?: number }>;
  setPractical(subject: string, epoch: string, enabled: boolean): Promise<void>;
  forPaper(paper: string): Promise<{ topics: SyllabusTopics | null; maximum?: number }>;
}

export interface LocalFiles {
  cancel(): Promise<void>;
  saveWithComponent(component: DB["components"][number], paper: Entity, previous: Entity|null): Promise<void>;
  changed(base: Entity, current?: Entity): boolean;
  export(format: "csv" | "json" | "recovery"): Promise<void>;
  preview(format: ImportFormat | "recovery", point?: string): Promise<{summary:string;token:string}>;
  apply(token:string): Promise<void>;
  points(): Promise<string[]>;
}

export type PairInfo = {
  endpoint?: string; device?: string; candidate?: string; dataset?: string;
  match?: string; registration?: string; code?: string; message?: string;
  eligible?: boolean; registered?: boolean; bootstrap?: boolean;
  preview?: string; replaced?: boolean; expires?: number;
  pending?: number; conflicts?: number; complete?: boolean;
};
export type PairRequest = Pick<PairInfo, "match" | "registration" | "candidate"> & {
  action: "inspect" | "issue" | "cancel" | "approve" | "revoke" | "begin" |
          "confirm" | "unpair" | "check" | "preview" | "activate" | "sync" | "cancel-sync";
};
export type SetupStage = SyllabusSelection["stage"];
export type SetupSubject = SyllabusSelection & { code: string; series: string | null };
export type SetupCatalogue = Record<string, {
  name: string;
  years: Record<number, {
    sourceYears: number[];
    revision: number;
    routes: Record<SetupStage, number[][]>;
  }>;
  series: string[];
  paperTitles: Record<number, string>;
  optionalPractical: boolean;
  variantReferenceYear: number | null;
}>;
export interface OnboardingService {
  options(): Promise<{ subjects: SetupCatalogue }>;
  skip(epoch: string): Promise<void>;
  finish(epoch: string, subjects: SetupSubject[]): Promise<void>;
}

export type AppearanceMode = "light" | "dark" | "system";

export interface Services {
  saveAppearance?: (mode: AppearanceMode) => Promise<void>;
  renameWorkspace?: (epoch: string, name: string | null) => Promise<void>;
  onboarding?: OnboardingService;
  syllabus?: SyllabusService;
  pairing?: (request: PairRequest) => Promise<PairInfo>;
  local?: LocalFiles;
  tracker: TrackerRepository;
  attachments: AttachmentService;
  transfer: TransferService;
  thresholds: ThresholdService;
}

export function withSavedRecord(state: DB, table: Table, item: Entity): DB {
  const rows = state[table];
  return {
    ...state,
    [table]: rows.some((row) => row.id === item.id)
      ? rows.map((row) => row.id === item.id ? item : row)
      : [...rows, item],
  };
}

// Subscribe before loading. A save during a pending read must not be undone
// by its response, and we still need the rest of that snapshot (e.g. imports).
export function observeWorkspace(
  tracker: TrackerRepository,
  render: (state: DB) => void,
  report: (error: Error | null) => void,
) {
  let state: DB | undefined;
  let request = 0;
  let refreshing = false;
  async function refresh() {
    const current = ++request;
    refreshing = true;
    try {
      const next = await tracker.loadState();
      if (current !== request) return;
      state = next;
      render(next);
      report(null);
    } catch (error) {
      if (current === request) report(error as Error);
    } finally {
      if (current === request) refreshing = false;
    }
  }
  const unsubscribe = tracker.subscribe((change) => {
    if (change.type === "saved" && state) {
      const { table, item } = change;
      state = withSavedRecord(state, table, item);
      render(state);
      if (!refreshing) return;
    }
    void refresh();
  });
  void refresh();
  return {
    refresh,
    dispose() {
      ++request;
      unsubscribe();
    },
  };
}

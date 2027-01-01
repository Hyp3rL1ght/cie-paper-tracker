export type Subject = { id: string; name: string; code: string };
export type Component = {
  id: string;
  subject: string;
  name: string;
  variant: string;
  stage: string;
};
export type Topic = {
  id: string;
  subject: string;
  name: string;
  version: string;
};
export type Exam = { id: string; subject: string; name: string; day: string };
export type Paper = {
  id: string;
  component: string;
  year: number;
  session: string;
};
export type Threshold = {
  id: string;
  paper: string;
  source: string;
  provenance: string;
  verified: boolean;
  bounds: Record<string, number>;
  maximum?: number | null;
};
export type Row = {
  label: string;
  earned: number | null;
  maximum: number | null;
  topic: string | null;
  category: string | null;
  note: string;
  resolved: boolean;
};
export type Attempt = {
  day_override?: boolean;
  id: string;
  paper: string;
  kind: string;
  status: string;
  day: string;
  mode: string;
  earned: number | null;
  maximum: number | null;
  rows: Row[];
  duration: number | null;
  notes: string;
};
export type Attachment = {
  id: string;
  paper: string;
  name: string;
  role: string;
  digest: string;
};
export type WorkspaceInfo = {
  name: string;
  customName: string | null;
  directory: string;
  epoch: string;
};
export type DB = {
  _workspace?: WorkspaceInfo;
  subjects: Subject[];
  components: Component[];
  topics: Topic[];
  exams: Exam[];
  papers: Paper[];
  thresholds: Threshold[];
  attempts: Attempt[];
  attachments: Attachment[];
  _practicalTracking?: Record<string, boolean>;
  _onboarding?: { status: "fresh" | "skipped" | "completed" | "existing"; epoch: string };
  _syllabusTopicViews?: Record<string, SyllabusTopicView[]>;
};
type SyllabusTopicView = {
  edition?: string;
  group: string;
  label: string;
  historicalLabel: string;
  context?: string | null;
  legacy: boolean;
  historicalGroup?: boolean;
  order: number;
  years: number[];
};
export type Table = Exclude<keyof DB, "_syllabusTopicViews" | "_onboarding" | "_practicalTracking" | "_workspace">;
export type Entity = DB[Table][number];
export type Save = (
  table: Table,
  item: Entity,
  previous?: Entity | null,
) => Promise<void>;
export type Remove = (table: Table, item: Entity) => Promise<void>;
export const id = () => crypto.randomUUID();
export function localDay(d = new Date()) {
  return [
    d.getFullYear(),
    String(d.getMonth() + 1).padStart(2, "0"),
    String(d.getDate()).padStart(2, "0"),
  ].join("-");
}
export function dateText(s: string) {
  return new Date(s + "T12:00:00").toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}
export function info(d: DB, p: Paper) {
  const c = d.components.find((c) => c.id === p.component)!,
    s = d.subjects.find((s) => s.id === c.subject)!;
  return {
    c,
    s,
    code: s.code + "/" + c.name + c.variant,
    title:
      s.name +
      " · " +
      s.code +
      "/" +
      c.name +
      c.variant +
      " · " +
      p.session +
      " " +
      p.year,
  };
}
export const blank = (paper: string): Attempt => ({
  id: id(),
  paper,
  day: localDay(),
  day_override: false,
  kind: "Full paper",
  status: "Draft",
  mode: "Quick",
  earned: null,
  maximum: null,
  rows: [],
  duration: null,
  notes: "",
});
export function result(a: Attempt, d: DB) {
  function total(key: "earned" | "maximum") {
    if (a.mode !== "Detailed") return a[key];
    if (!a.rows.length || a.rows.some((row) => row[key] === null)) return null;
    return a.rows.reduce((sum, row) => sum + row[key]!, 0);
  }
  const earned = total("earned"),
    maximum = total("maximum");
  const pct =
    earned !== null && maximum && earned >= 0 && earned <= maximum
      ? (100 * earned) / maximum
      : null;
  const t = d.thresholds.find((t) => t.paper === a.paper && t.verified);
  const grade =
    pct !== null &&
    a.kind === "Full paper" &&
    t &&
    (t.maximum == null || t.maximum === maximum)
      ? ([..."ABCDE"].find(
          (g) => t.bounds[g] !== undefined && earned! >= t.bounds[g],
        ) ?? "U")
      : null;
  return { earned, maximum, pct, grade };
}
export const percent = (p: number | null) =>
  p === null ? "—" : Number(p.toFixed(1)) + "%";
export function summary(a: Attempt[], d: DB) {
  const results = a
      .filter((a) => a.status === "Completed" && a.kind === "Full paper")
      .map((a) => result(a, d)),
    grades = results.flatMap((r) =>
      r.grade ? ["UEDCBA".indexOf(r.grade)] : [],
    );
  return {
    count: results.length,
    pct: results.length
      ? results.reduce((n, r) => n + r.pct!, 0) / results.length
      : null,
    grade: grades.length
      ? "UEDCBA"[Math.round(grades.reduce((a, b) => a + b) / grades.length)]
      : "N/A",
    known: grades.length,
  };
}
export function questions(attempts: Attempt[]) {
  return attempts
    .filter((a) => a.status === "Completed" && a.mode !== "Quick")
    .flatMap((a) => a.rows.map((r, index) => ({ a, r, index })));
}
export function topicView(d: DB, topic: string, year?: number) {
  const views = d._syllabusTopicViews?.[topic];
  return views?.find(view => view.years.includes(year ?? 0)) ?? views?.[0];
}

export function historicalTopic(d: DB, topic: string) {
  const views = d._syllabusTopicViews?.[topic];
  return !!views?.length && views.every(view => view.legacy);
}

export function syllabusTopicLabel(view: SyllabusTopicView | undefined, historical = false) {
  if (!view) return undefined;
  const label = historical ? view.historicalLabel : view.label;
  return view.context ? `${label} · ${view.context}` : label;
}

export function topicLabel(d: DB, topic: Topic, mixedSubjects: boolean, year?: number, historical = false) {
  const name = syllabusTopicLabel(topicView(d, topic.id, year), historical) ?? topic.name;
  const subject = mixedSubjects && d.subjects.find(item => item.id === topic.subject);
  return subject ? `${name} · ${subject.code}` : name;
}

export function compareTopics(d: DB, left: Topic, right: Topic) {
  const leftView = topicView(d, left.id), rightView = topicView(d, right.id);
  return (d.subjects.find(subject => subject.id === left.subject)?.code ?? "").localeCompare(
    d.subjects.find(subject => subject.id === right.subject)?.code ?? "",
  ) || (leftView?.order ?? Infinity) - (rightView?.order ?? Infinity) ||
    topicLabel(d, left, false).localeCompare(topicLabel(d, right, false), undefined, { numeric: true });
}

export function markingTopicOptions(
  d: DB, topics: Topic[], syllabus: {
    managed: string[];
    eligible: { id: string; label: string; parent?: string | null; parentLabel?: string | null }[];
  } | null,
  selected: string | null, year?: number,
): { id: string; label: string | null; items: [string, string][] }[] {
  const ids = new Set(topics.map(topic => topic.id));
  const groups = new Map<string, { id: string; label: string | null; items: [string, string][] }>();
  const offered = new Set<string>();
  for (const topic of syllabus?.eligible ?? []) {
    if (!ids.has(topic.id)) continue;
    const id = topic.parent ?? topic.id;
    const group = groups.get(id) ?? { id, label: topic.parentLabel ?? null, items: [] };
    group.items.push([topic.id, topic.label]);
    groups.set(id, group);
    offered.add(topic.id);
  }
  const managed = new Set(syllabus?.managed ?? []);
  const other = topics.filter(topic => !offered.has(topic.id) && (
    topic.id === selected || (!managed.has(topic.id) && !d._syllabusTopicViews?.[topic.id])
  )).map<[string, string]>(topic => [topic.id, topicLabel(d, topic, false, year, true)]);
  return [...groups.values(), { id: "other", label: null, items: other }];
}

export function priorities(attempts: Attempt[], d: DB) {
  const papers = new Map(d.papers.map(paper => [paper.id, paper.year]));
  const topics = new Map(d.topics.map(topic => [topic.id, topic]));
  const groups = new Map<string, { topic: Topic; label: string; order: number; historical: boolean; count: number; max: number; lost: number }>();
  for (const { a, r } of questions(attempts)) {
    const topic = r.topic && topics.get(r.topic);
    if (!topic) continue;
    const view = topicView(d, topic.id, papers.get(a.paper));
    const key = view?.group ?? topic.id;
    const group = groups.get(key) ?? {
      topic, label: syllabusTopicLabel(view) ?? topic.name, order: view?.order ?? Infinity,
      historical: view?.historicalGroup ?? false,
      count: 0, max: 0, lost: 0,
    };
    group.count++;
    group.max += r.maximum ?? 0;
    group.lost += (r.maximum ?? 0) - (r.earned ?? 0);
    groups.set(key, group);
  }
  return [...groups].map(([key, group]) => ({
    ...group, key, accuracy: group.max ? 100 * (group.max - group.lost) / group.max : null,
  })).sort((a, b) => b.lost - a.lost || (a.accuracy ?? 0) - (b.accuracy ?? 0) || a.order - b.order);
}

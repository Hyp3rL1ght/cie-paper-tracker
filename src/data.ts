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
export type DB = {
  subjects: Subject[];
  components: Component[];
  topics: Topic[];
  exams: Exam[];
  papers: Paper[];
  thresholds: Threshold[];
  attempts: Attempt[];
  attachments: Attachment[];
};
export type Table = keyof DB;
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
export function priorities(attempts: Attempt[], d: DB) {
  const rows = questions(attempts);
  return d.topics
    .map((topic) => {
      const tagged = rows.filter((x) => x.r.topic === topic.id),
        earned = tagged.reduce((n, x) => n + x.r.earned!, 0),
        max = tagged.reduce((n, x) => n + x.r.maximum!, 0);
      return {
        topic,
        count: tagged.length,
        max,
        lost: max - earned,
        accuracy: max ? (earned / max) * 100 : null,
      };
    })
    .filter((x) => x.count)
    .sort((a, b) => b.lost - a.lost || (a.accuracy ?? 0) - (b.accuracy ?? 0));
}
export async function api(url: string, options?: RequestInit) {
  const response = await fetch("/api/" + url, {
    ...options,
    headers: { "X-Tracker": "local", ...options?.headers },
  });
  const data = await response.json().catch(() => null);
  if (!response.ok)
    throw Error(data?.detail || "Request failed (" + response.status + ")");
  return data;
}

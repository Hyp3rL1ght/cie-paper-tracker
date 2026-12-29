import { info, syllabusTopicLabel, topicView, type Attempt, type DB, type Row } from "./data.ts";
import { errorType, type ErrorType } from "./errorTypes.ts";

type Entry = {
  attempt: Attempt;
  row: Row;
  index: number;
  note: string;
  marksLost: number | null;
  paperCode: string;
  component: string;
  attemptNumber: number;
  examYear: number;
  stage: string;
  session: string;
  subject: string;
  subjectCode: string;
  subjectId: string;
  edition?: string;
  topic: string | null;
};

type Group = {
  key: string;
  label: string;
  order: number;
  subject: string;
  entries: Entry[];
};

export type NotesFilter = "all" | "with" | "without";

function marksLost({ earned, maximum }: Row) {
  return typeof earned === "number" && Number.isFinite(earned) &&
    typeof maximum === "number" && Number.isFinite(maximum) &&
    earned >= 0 && maximum > 0 && maximum <= 100000 && earned <= maximum
    ? maximum - earned
    : null;
}

export function compileErrorLog(d: DB, subject: string) {
  const papers = new Map(d.papers.map(paper => [paper.id, paper]));
  const topics = new Map(d.topics.map(topic => [topic.id, topic]));
  const groups = new Map<string, Group>();
  const attemptCounts = new Map<string, number>();
  for (const attempt of d.attempts) {
    const paper = papers.get(attempt.paper);
    if (!paper) continue;
    const { c, s, code } = info(d, paper);
    if (subject && s.id !== subject) continue;
    const attemptNumber = (attemptCounts.get(paper.id) ?? 0) + 1;
    attemptCounts.set(paper.id, attemptNumber);
    attempt.rows.forEach((row, index) => {
      const note = row.note?.trim() ? row.note : "";
      const lost = marksLost(row);
      if (!note && (lost === null || lost === 0)) return;
      const topic = row.topic ? topics.get(row.topic) : undefined;
      const view = topic && topicView(d, topic.id, paper.year);
      const key = view?.group ?? topic?.id ?? "untagged";
      let group = groups.get(key);
      if (!group) {
        group = {
          key,
          label: syllabusTopicLabel(view) ?? topic?.name ?? "Untagged",
          order: view?.order ?? Infinity,
          subject: topic ? s.name : "",
          entries: [],
        };
        groups.set(key, group);
      }
      group.entries.push({
        attempt, row, index, note, marksLost: lost, paperCode: code, component: paper.component,
        attemptNumber, examYear: paper.year, stage: c.stage,
        session: `${paper.session} ${paper.year}`, subject: s.name, subjectCode: s.code, subjectId: s.id,
        edition: view?.edition, topic: syllabusTopicLabel(view, true) ?? topic?.name ?? null,
      });
    });
  }
  return [...groups.values()].sort((a, b) =>
    Number(a.key === "untagged") - Number(b.key === "untagged") ||
    a.subject.localeCompare(b.subject) || a.order - b.order ||
    a.label.localeCompare(b.label, undefined, { numeric: true }));
}

export function filterErrorLog(
  groups: Group[], topic: string, component: string, search: string, notes: NotesFilter = "all",
  classification: ErrorType | "all" = "all",
) {
  const term = search.trim().toLowerCase();
  return groups
    .filter(group => !topic || group.key === topic)
    .map(group => ({
      ...group,
      entries: group.entries.filter(entry =>
        (!component || entry.component === component) &&
        (classification === "all" || errorType(entry.row.category) === classification) &&
        (notes === "all" || Boolean(entry.note) === (notes === "with")) &&
        entry.note.toLowerCase().includes(term)),
    }))
    .filter(group => group.entries.length);
}

import { info, syllabusTopicLabel, topicView, type Attempt, type DB, type Row } from "./data.ts";

type Entry = {
  attempt: Attempt;
  row: Row;
  index: number;
  note: string;
  paperCode: string;
  component: string;
  session: string;
  subject: string;
  topic: string | null;
};

type Group = {
  key: string;
  label: string;
  order: number;
  subject: string;
  entries: Entry[];
};

export function compileErrorLog(d: DB, subject: string) {
  const papers = new Map(d.papers.map(paper => [paper.id, paper]));
  const topics = new Map(d.topics.map(topic => [topic.id, topic]));
  const groups = new Map<string, Group>();
  for (const attempt of d.attempts) {
    const paper = papers.get(attempt.paper);
    if (!paper) continue;
    const { s, code } = info(d, paper);
    if (subject && s.id !== subject) continue;
    attempt.rows.forEach((row, index) => {
      const note = row.note;
      if (!note?.trim()) return;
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
        attempt, row, index, note, paperCode: code, component: paper.component,
        session: `${paper.session} ${paper.year}`,
        subject: s.name, topic: syllabusTopicLabel(view, true) ?? topic?.name ?? null,
      });
    });
  }
  return [...groups.values()].sort((a, b) =>
    Number(a.key === "untagged") - Number(b.key === "untagged") ||
    a.subject.localeCompare(b.subject) || a.order - b.order ||
    a.label.localeCompare(b.label, undefined, { numeric: true }));
}

export function filterErrorLog(groups: Group[], topic: string, component: string, search: string) {
  const term = search.trim().toLowerCase();
  return groups
    .filter(group => !topic || group.key === topic)
    .map(group => ({
      ...group,
      entries: group.entries.filter(entry =>
        (!component || entry.component === component) && entry.note.toLowerCase().includes(term)),
    }))
    .filter(group => group.entries.length);
}

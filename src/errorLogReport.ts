import { localDay, type DB } from "./data.ts";
import { compileErrorLog } from "./errorLog.ts";
import { errorTypeLabel } from "./errorTypes.ts";
import type { SyllabusService } from "./repository.ts";

export const exportScopes = [
  ["filtered", "Current filtered results"],
  ["subject", "Entire selected subject"],
  ["all", "All subjects"],
] as const;

export type ExportScope = typeof exportScopes[number][0];
export type ExportSettings = { scope: ExportScope; summary: boolean; notesOnly: boolean };
type SyllabusOptions = Awaited<ReturnType<SyllabusService["options"]>>;

type ExportEntry = { heading: string; details: string[]; note: string };
type ExportTopic = { label: string; entries: ExportEntry[] };
type ExportSubject = { label: string; topics: ExportTopic[] };

export function prepareErrorLogReport(
  d: DB,
  visible: ReturnType<typeof compileErrorLog>,
  subjectId: string,
  filters: string[],
  settings: ExportSettings,
  syllabus?: SyllabusOptions,
  date = localDay(),
) {
  const selected = d.subjects.find(subject => subject.id === subjectId);
  const groups = settings.scope === "filtered" ? visible
    : settings.scope === "subject" && !selected ? []
    : compileErrorLog(d, settings.scope === "subject" ? subjectId : "");
  const scopeLabel = exportScopes.find(([id]) => id === settings.scope)![1];
  const target = settings.scope === "all" || !selected ? null : selected;
  const topics = new Set<string>();
  const sections = new Map<string, ExportSubject>();
  let count = 0;
  let totalLost = 0;

  for (const group of groups) {
    const bySubject = new Map<string, ExportTopic>();
    for (const entry of group.entries) {
      if (settings.notesOnly && !entry.note) continue;
      let section = sections.get(entry.subjectId);
      if (!section) {
        section = { label: `${entry.subject} (${entry.subjectCode})`, topics: [] };
        sections.set(entry.subjectId, section);
      }
      let topic = bySubject.get(entry.subjectId);
      if (!topic) {
        topic = { label: group.label, entries: [] };
        bySubject.set(entry.subjectId, topic);
        section.topics.push(topic);
      }
      if (group.key !== "untagged") topics.add(group.key);
      count++;
      totalLost += entry.marksLost ?? 0;

      const supported = syllabus?.subjects[entry.subjectCode]?.find(edition => edition.years.includes(entry.examYear));
      const configured = syllabus?.selections
        .filter(selection => selection.subject === entry.subjectId)
        .sort((a, b) => Math.abs(a.year - entry.examYear) - Math.abs(b.year - entry.examYear) || b.year - a.year)[0];
      const edition = entry.edition ?? supported?.edition ?? configured?.edition;
      const classification = errorTypeLabel(entry.row.category);
      topic.entries.push({
        heading: `${entry.paperCode} · ${entry.session} · Q${entry.row.label}`,
        details: [
          `Attempt ${entry.attemptNumber} · ${entry.attempt.day} · ${entry.attempt.status}`,
          [entry.stage ? `Stage: ${entry.stage}` : "", edition ? `Syllabus edition: ${edition}` : ""].filter(Boolean).join(" · "),
          `Marks awarded: ${entry.row.earned ?? "—"} / ${entry.row.maximum ?? "—"} · Marks lost: ${entry.marksLost === null ? "Unavailable" : formatMarks(entry.marksLost)}`,
          classification ? `Error type: ${classification}` : "",
          entry.topic && entry.topic !== group.label ? `Tagged topic: ${entry.topic}` : "",
        ].filter(Boolean),
        note: entry.note,
      });
    }
  }

  const slug = target ? `${target.code}-${target.name}` : settings.scope === "filtered" ? "filtered-results" : "all-subjects";
  const safeSlug = slug.normalize("NFKD").replace(/[^a-z0-9]+/gi, "-").replace(/^-|-$/g, "").toLowerCase();
  return {
    title: "CIE Tracker Error Log",
    filename: `cie-error-log-${safeSlug.slice(0, 90) || "subject"}-${date}`,
    metadata: [
      `Export date: ${date}`,
      `Scope: ${scopeLabel}`,
      `Subject: ${target ? `${target.name} (${target.code})` : "All subjects"}`,
      ...(settings.scope === "filtered" ? filters : ["Page filters: Not applied"]),
      `Notes-only export: ${settings.notesOnly ? "Yes" : "No"}`,
    ],
    summary: settings.summary ? [
      `Unique question entries: ${count}`,
      `Total marks lost: ${formatMarks(totalLost)}`,
      `Represented topics: ${topics.size}`,
    ] : [],
    subjects: [...sections.values()].sort((a, b) => a.label.localeCompare(b.label)),
    count,
  };
}

export type ErrorLogReport = ReturnType<typeof prepareErrorLogReport>;
export const emptyReportNote = "No notes added";

function formatMarks(value: number) {
  return String(Number(value.toPrecision(12)));
}

function markdownText(value: string) {
  return value.replace(/\r?\n/g, " ").replace(/[\\`*_<>\[\]~&]/g, "\\$&");
}

export function errorLogMarkdown(report: ErrorLogReport) {
  const sections = [
    `# ${report.title}`,
    report.metadata.map(line => markdownText(line)).join("  \n"),
  ];
  if (report.summary.length) sections.push(`## Summary\n\n${report.summary.map(line => `- ${line}`).join("\n")}`);
  for (const subject of report.subjects) {
    sections.push(`## ${markdownText(subject.label)}`);
    for (const topic of subject.topics) {
      sections.push(`### ${markdownText(topic.label)}`);
      for (const entry of topic.entries) {
        sections.push(`#### ${markdownText(entry.heading)}`, entry.details.map(line => markdownText(line)).join("  \n"));
        if (entry.note) {
          const fence = "~".repeat(Math.max(3, ...[...entry.note.matchAll(/~+/g)].map(match => match[0].length + 1)));
          sections.push(`${fence}text\n${entry.note}\n${fence}`);
        } else {
          sections.push(`_${emptyReportNote}_`);
        }
      }
    }
  }
  return sections.join("\n\n") + "\n";
}

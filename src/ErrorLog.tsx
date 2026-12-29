import { useMemo, useState } from "react";
import { Download, Search } from "lucide-react";
import { dateText, type DB } from "./data";
import { compileErrorLog, filterErrorLog, type NotesFilter } from "./errorLogCore";
import { Empty, Field, Select, pairs } from "./ui";
import { errorType, errorTypeLabel, errorTypes, type ErrorType } from "./errorTypes";
import { ErrorLogExport } from "./ErrorLogExport";
import { MathNote } from "./MathNote";

export function ErrorLog({ d }: { d: DB }) {
  const [subject, setSubject] = useState("");
  const [component, setComponent] = useState("");
  const [topic, setTopic] = useState("");
  const [search, setSearch] = useState("");
  const [notes, setNotes] = useState<NotesFilter>("all");
  const [classification, setClassification] = useState<ErrorType | "all">("all");
  const [exporting, setExporting] = useState(false);
  const groups = useMemo(() => compileErrorLog(d, subject), [d, subject]);
  const topicFilter = groups.some(group => group.key === topic) ? topic : "";
  const visible = useMemo(() => filterErrorLog(groups, topicFilter, component, search, notes, classification),
    [groups, topicFilter, component, search, notes, classification]);
  const count = visible.reduce((sum, group) => sum + group.entries.length, 0);
  const components = d.components.filter(c => !subject || c.subject === subject);
  const componentItems = components.map<[string, string]>(c => [
    c.id, `${d.subjects.find(s => s.id === c.subject)?.code}/${c.name}${c.variant}`,
  ]);
  const notesLabel = notes === "all" ? "All entries" : notes === "with" ? "With notes" : "Without notes";

  return (
    <section className="panel errorLog" aria-label="Question mistakes and notes">
      <div className="filters">
        <Field label="Subject">
          <Select label="Subject" all="All subjects" value={subject}
            items={d.subjects.map(s => [s.id, s.name])}
            onChange={value => { setSubject(value); setComponent(""); setTopic(""); }} />
        </Field>
        <Field label="Topic">
          <Select label="Topic" all="All topics" value={topicFilter}
            items={groups.map(group => [
              group.key,
              !subject && group.subject ? `${group.label} · ${group.subject}` : group.label,
            ])}
            onChange={setTopic} />
        </Field>
        <Field label="Component">
          <Select label="Component" all="All components" value={component}
            items={componentItems}
            onChange={setComponent} />
        </Field>
        <Field label="Error type">
          <Select label="Error type" all="All error types" value={classification === "all" ? "" : classification}
            items={pairs([...errorTypes])}
            onChange={value => setClassification(value ? errorType(value) : "all")} />
        </Field>
        <Field label="Entries">
          <Select label="Entries" value={notes}
            items={[["all", "All entries"], ["with", "With notes"], ["without", "Without notes"]]}
            onChange={value => setNotes(value === "with" || value === "without" ? value : "all")} />
        </Field>
        <label className="field">
          <span>Search notes</span>
          <span className="search">
            <Search size={16} aria-hidden="true" />
            <input type="search" aria-label="Search notes" value={search}
              onChange={e => setSearch(e.target.value)} />
          </span>
        </label>
      </div>
      <div className="split errorLogActions">
        <p className="sub" role="status">{count} {count === 1 ? "entry" : "entries"}</p>
        <button onClick={() => setExporting(true)}><Download size={16} />Export</button>
      </div>
      {exporting && <ErrorLogExport d={d} visible={visible} subject={subject} close={() => setExporting(false)}
        filters={[
          `Topic: ${groups.find(group => group.key === topicFilter)?.label ?? "All topics"}`,
          `Component: ${componentItems.find(([key]) => key === component)?.[1] ?? "All components"}`,
          `Error type: ${classification === "all" ? "All error types" : classification}`,
          `Entries: ${notesLabel}`,
          `Search notes: ${search.trim() || "None"}`,
        ]} />}
      {count ? (
        <>
          {visible.map(group => (
            <details className="question noteGroup" key={group.key} open>
              <summary>
                {group.label}
                {!subject && group.subject && <small> · {group.subject}</small>}
              </summary>
              <ul>
                {group.entries.map(({ attempt, index, row, note, marksLost, paperCode, session, topic, subject }) => (
                  <li key={`${attempt.id}/${index}`}>
                    <p className="entryMarks">
                      <strong>{marksLost === null
                        ? "Marks lost unavailable"
                        : `${Number(marksLost.toPrecision(12))} ${marksLost === 1 ? "mark" : "marks"} lost`}</strong>
                      {" · "}{row.earned ?? "—"} / {row.maximum ?? "—"} marks awarded
                    </p>
                    {note ? <MathNote note={note} /> : <p className="sub noteText">No notes added</p>}
                    <small>
                      <a href={`#mark-paper/${attempt.id}`}>{paperCode} · {session}</a>
                      {" · "}{subject}
                      {topic && topic !== group.label && ` · ${topic}`}
                      {" · "}Q{row.label}
                      {" · "}{dateText(attempt.day)} · {attempt.status}
                      {errorTypeLabel(row.category) && ` · ${errorTypeLabel(row.category)}`}
                    </small>
                  </li>
                ))}
              </ul>
            </details>
          ))}
        </>
      ) : subject || component || topicFilter || search.trim() || notes !== "all" || classification !== "all" ? (
        <Empty title="No matching entries">Adjust the filters or search.</Empty>
      ) : (
        <Empty title="No Error Log entries yet">Questions appear here when they lose marks or have notes.</Empty>
      )}
    </section>
  );
}

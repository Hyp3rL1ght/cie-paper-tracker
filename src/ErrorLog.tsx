import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { dateText, type DB } from "./data";
import { compileErrorLog, filterErrorLog } from "./errorLog";
import { Empty, Field, Select } from "./ui";

export function ErrorLog({ d }: { d: DB }) {
  const [subject, setSubject] = useState("");
  const [component, setComponent] = useState("");
  const [topic, setTopic] = useState("");
  const [search, setSearch] = useState("");
  const groups = useMemo(() => compileErrorLog(d, subject), [d, subject]);
  const topicFilter = groups.some(group => group.key === topic) ? topic : "";
  const visible = filterErrorLog(groups, topicFilter, component, search);
  const count = visible.reduce((sum, group) => sum + group.entries.length, 0);
  const components = d.components.filter(c => !subject || c.subject === subject);

  return (
    <section className="panel errorLog" aria-label="Question notes">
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
            items={components.map(c => [
              c.id,
              `${d.subjects.find(s => s.id === c.subject)?.code}/${c.name}${c.variant}`,
            ])}
            onChange={setComponent} />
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
      {count ? (
        <>
          <p className="sub" role="status">{count} {count === 1 ? "note" : "notes"}</p>
          {visible.map(group => (
            <details className="question noteGroup" key={group.key} open>
              <summary>
                {group.label}
                {!subject && group.subject && <small> · {group.subject}</small>}
              </summary>
              <ul>
                {group.entries.map(({ attempt, index, row, note, paperCode, session, topic, subject }) => (
                  <li key={`${attempt.id}/${index}`}>
                    <p className="noteText">{note}</p>
                    <small>
                      <a href={`#mark-paper/${attempt.id}`}>{paperCode} · {session}</a>
                      {" · "}{subject}
                      {topic && topic !== group.label && ` · ${topic}`}
                      {" · "}Q{row.label} · {row.earned ?? "—"} / {row.maximum ?? "—"} marks
                      {" · "}{dateText(attempt.day)} · {attempt.status}
                    </small>
                  </li>
                ))}
              </ul>
            </details>
          ))}
        </>
      ) : subject || component || topicFilter || search.trim() ? (
        <Empty title="No matching notes">Adjust the filters or search.</Empty>
      ) : (
        <Empty title="No question notes yet">Add notes to a question while marking a paper.</Empty>
      )}
    </section>
  );
}

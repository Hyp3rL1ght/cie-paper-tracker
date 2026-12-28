import { useEffect, useState } from "react";
import type { Subject, Topic } from "./data";
import type { SyllabusPlan, SyllabusSelection, SyllabusService, SyllabusTopics } from "./repository";
import { Field } from "./ui";

export function SyllabusSetup({ subject, service, close }: {
  subject: Subject;
  service: SyllabusService;
  close: () => void;
}) {
  const [options, setOptions] = useState<Awaited<ReturnType<SyllabusService["options"]>>>();
  const [year, setYear] = useState(2028);
  const [stage, setStage] = useState<SyllabusSelection["stage"]>("AS");
  const [route, setRoute] = useState("");
  const [plan, setPlan] = useState<SyllabusPlan>();
  const [choices, setChoices] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    service.options().then(result => {
      if (!current) return;
      const previous = result.selections.find(row => row.subject === subject.id && row.year === 2028)
        ?? result.selections.find(row => row.subject === subject.id);
      if (previous) {
        setYear(previous.year);
        setStage(previous.stage);
        setRoute(previous.papers.join(","));
      }
      setOptions(result);
    }).catch((err: Error) => {
      if (current) {
        setFailed(true);
        setError(err.message);
      }
    });
    return () => { current = false; };
  }, [service, subject.id]);

  const editions = options?.subjects[subject.code] ?? [];
  const entry = editions.find(document => document.years.includes(year));
  const routes = entry?.routes[stage] ?? [];
  const papers = routes.find(group => group.join(",") === route) ?? routes[0];
  const source = entry?.sources.find(document => document.years.includes(year));

  function reset() {
    setPlan(undefined);
    setChoices({});
    setMessage("");
    setError("");
  }

  async function execute(apply: boolean) {
    if (busy || !papers) return;
    const selection = { year, stage, papers };
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (apply && plan) {
        const result = await service.apply(subject.id, { ...selection, revision: plan.revision, choices });
        setPlan(undefined);
        setChoices({});
        setMessage(`${result.added} added, ${result.linked} linked, ${result.unresolved} left for review.`);
      } else {
        setChoices({});
        setPlan(await service.preview(subject.id, selection));
      }
    } catch (err) {
      if (apply) setPlan(undefined);
      setError(err instanceof Error ? err.message : "Could not update syllabus topics.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="form">
      <div className="listRow">
        <b>Syllabus topics · {subject.name}</b>
        <button disabled={busy} onClick={close}>Close</button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!options && !failed && <p role="status">Loading syllabus catalogue…</p>}
      {options && !editions.length && <p>This subject has no bundled syllabus. Add its topics in Syllabus topics.</p>}
      {editions.length > 0 && <>
        <div className="two">
          <Field label="Examination year">
            <select disabled={busy} value={year} onChange={e => { reset(); setYear(Number(e.target.value)); }}>
              {[...new Set(editions.flatMap(document => document.years))].sort((a, b) => a - b).map(value => <option key={value}>{value}</option>)}
            </select>
          </Field>
          <Field label="Stage">
            <select disabled={busy} value={stage} onChange={e => { reset(); setRoute(""); setStage(e.target.value === "AS" ? "AS" : "A2"); }}>
              <option value="AS">AS Level</option>
              <option value="A2">A2 components</option>
            </select>
          </Field>
        </div>
        <Field label="Exam components">
          <select disabled={busy} value={papers?.join(",")} onChange={e => { reset(); setRoute(e.target.value); }}>
            {routes.map(group => <option key={group.join(",")} value={group.join(",")}>Papers {group.join(" + ")}</option>)}
          </select>
        </Field>
        {source && <p className="sub">
          <a href={source.url} target="_blank" rel="noreferrer">Cambridge syllabus, version {source.revision}</a>
          {source.update && <> · <a href={source.update} target="_blank" rel="noreferrer">Official update</a></>}
        </p>}
        <button disabled={busy || !papers} onClick={() => void execute(false)}>Preview topics</button>
        {plan && <>
          <p>{plan.rows.filter(row => row.action === "add").length} new topics · {plan.rows.filter(row => row.action === "link").length} matched · {plan.rows.filter(row => row.action === "present").length} already linked</p>
          {plan.rows.filter(row => row.action === "review").map(row => (
            <Field key={row.node} label={`Review ${row.label}`}>
              {row.candidates?.length ? <select disabled={busy} value={choices[row.node] ?? ""} onChange={e => {
                const value = e.target.value;
                setChoices(previous => {
                  const next = { ...previous };
                  if (value) next[row.node] = value;
                  else delete next[row.node];
                  return next;
                });
              }}>
                <option value="">Leave for review</option>
                {row.candidates.map(topic => <option key={topic.id} value={topic.id} disabled={Object.entries(choices).some(([node, id]) => node !== row.node && id === topic.id)}>{topic.name} · {topic.version}</option>)}
              </select> : <p className="sub">The matching local topic is already linked to another entry.</p>}
            </Field>
          ))}
          <details>
            <summary>View syllabus topics</summary>
            <ul>{plan.rows.map(row => <li key={row.node}>{row.label}</li>)}</ul>
          </details>
          <button className="primary" disabled={busy} onClick={() => void execute(true)}>Apply syllabus topics</button>
        </>}
        {message && <p role="status">{message}</p>}
      </>}
    </div>
  );
}

export function markingTopicOptions(
  topics: Topic[], syllabus: SyllabusTopics | null, selected: string | null,
): [string, string][] {
  const fallback = topics.filter(topic => topic.id === selected ||
    !syllabus?.managed.includes(topic.id));
  const eligible = syllabus?.eligible ?? [];
  const ids = new Set(topics.map(topic => topic.id));
  const ordered: [string, string][] = eligible
    .filter(topic => ids.has(topic.id))
    .map(topic => [topic.id, topic.label]);
  return ordered.concat(fallback.filter(topic => !eligible.some(official => official.id === topic.id))
    .map(topic => [topic.id, topic.name + " · " + topic.version]));
}

import { useEffect, useState } from "react";
import type { Subject } from "./data";
import type { SyllabusPlan, SyllabusSelection, SyllabusService } from "./repository";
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
  const [addComponents, setAddComponents] = useState(true);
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
  const assessment = options?.assessments?.[subject.code];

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
        const result = await service.apply(subject.id, { ...selection, revision: plan.revision, choices, addComponents: !!assessment && addComponents });
        setPlan(undefined);
        setChoices({});
        const components = result.componentsAdded === undefined ? "" : ` ${result.componentsAdded} paper variants added.`;
        setMessage(`${result.added} added, ${result.linked} linked, ${result.unresolved} left for review.${components}`);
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
            <select disabled={busy} value={stage} onChange={e => { reset(); setRoute(""); setStage(e.target.value as SyllabusSelection["stage"]); }}>
              <option value="AS">AS Level</option>
              <option value="A2">A2 components</option>
              {entry?.routes.A && <option value="A">Full A Level</option>}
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
        {assessment && papers && <details>
          <summary>Paper marks, weightings and variants</summary>
          <ul>{papers.map(paper => {
            const detail = assessment.papers[paper];
            return <li key={paper}>Paper {paper} · {detail.title} · {detail.maximum} marks · {detail.asWeight === null ? "" : `${detail.asWeight}% of AS Level · `}{detail.aLevelWeight}% of full A Level</li>;
          })}</ul>
          <p className="sub">Paper codes seen in Cambridge’s {assessment.variantReferenceYear} tables. Check your paper for its exact code.</p>
          <ul>{Object.entries(assessment.sessionComponents).map(([session, codes]) => <li key={session}>{session} · {codes.filter(code => papers.includes(Number(code[0]))).join(", ")}</li>)}</ul>
        </details>}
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
                {row.candidates.map(topic => <option key={topic.id} value={topic.id} disabled={Object.entries(choices).some(([node, id]) => node !== row.node && id === topic.id)}>{row.label}{(row.candidates?.length ?? 0) > 1 ? ` · ${topic.version}` : ""}</option>)}
              </select> : <p className="sub">The matching local topic is already linked to another entry.</p>}
            </Field>
          ))}
          <details>
            <summary>View syllabus topics</summary>
            {plan.rows.some(row => row.component !== undefined) ? papers.map(paper => (
              <div key={paper}>
                <b>Paper {paper}</b>
                <ul>{plan.rows.filter(row => row.component === paper).map(row => <li key={row.node}>{row.label}</li>)}</ul>
              </div>
            )) : <ul>{plan.rows.map(row => <li key={row.node}>{row.label}</li>)}</ul>}
          </details>
          {assessment && <label className="check"><input type="checkbox" checked={addComponents} disabled={busy} onChange={e => setAddComponents(e.target.checked)} /> Add the listed paper variants to Settings</label>}
          <button className="primary" disabled={busy} onClick={() => void execute(true)}>Apply syllabus topics</button>
        </>}
        {message && <p role="status">{message}</p>}
      </>}
    </div>
  );
}

import { useServices } from "./Services";
import { ThresholdLookup } from "./ThresholdLookup";
import { ErrorTypeField } from "./ErrorTypeField";
import { useEffect, useRef, useState } from "react";
import { Check, Plus, Trash2, Save as Disk, PencilLine } from "lucide-react";
import {
  type DB,
  type Attempt,
  type Row,
  type Save,
  blank,
  localDay,
  result,
  info,
  percent,
  markingTopicOptions,
} from "./data";
import { Empty, Field, Select, pairs } from "./ui";
import { Editor } from "./Catalog";
import type { SyllabusTopics } from "./repository";
export function MarkPage({
  d,
  selected,
  edit,
  save,
  finish,
  guard,
}: {
  d: DB;
  selected: Attempt | null;
  edit: (a: Attempt) => void;
  save: Save;
  finish: () => void;
  guard: (fn: (() => Promise<boolean>) | null) => void;
}) {
  const [paper, P] = useState(d.papers[0]?.id || ""),
    [adding, A] = useState(false);
  if (selected)
    return (
      <MarkForm
        key={selected.id}
        initial={selected}
        d={d}
        save={save}
        finish={finish}
        guard={guard}
      />
    );
  return (
    <section className="panel">
      <h2>
        <PencilLine />
        Start a marking session
      </h2>
      <div className="form">
        {d.papers.length ? (
          <>
            <Field label="Paper">
              <Select
                value={paper}
                onChange={P}
                items={d.papers.map((p) => [p.id, info(d, p).title])}
                label="Paper"
              />
            </Field>
            <div className="actions">
              <button
                className="primary"
                onClick={() => edit(blank(paper || d.papers[0].id))}
              >
                Start attempt
              </button>
              <button onClick={() => A(true)}>Add paper</button>
            </div>
          </>
        ) : (
          <>
            <Empty title="Choose your first paper">
              Add its syllabus, session and variant to begin marking.
            </Empty>
            <button className="primary" onClick={() => A(true)}>
              Add a paper
            </button>
          </>
        )}
        {d.attempts.some((a) => a.status === "Draft") && (
          <>
            <h3>Resume a draft</h3>
            {d.attempts
              .filter((a) => a.status === "Draft")
              .map((a) => (
                <button className="listRow" key={a.id} onClick={() => edit(a)}>
                  {
                    info(
                      d,
                      d.papers.find((p) => p.id === a.paper)!,
                    ).title
                  }{" "}
                  · {a.day}
                </button>
              ))}
          </>
        )}
      </div>
      {adding && (
        <Editor
          d={d}
          k="papers"
          save={save}
          close={() => A(false)}
          done={(p) => edit(blank(p))}
        />
      )}
    </section>
  );
}
function MarkForm({
  initial,
  d,
  save,
  finish,
  guard,
}: {
  initial: Attempt;
  d: DB;
  save: Save;
  finish: () => void;
  guard: (fn: (() => Promise<boolean>) | null) => void;
}) {
  const { local, syllabus } = useServices();
  const [topicLoad, setTopicLoad] = useState<{ paper: string; topics: SyllabusTopics | null; error?: string }>();
  const completing = useRef(false);
  const [a, A] = useState(initial),
    [status, S] = useState(
      initial.status === "Draft" ? "Draft ready" : "Completed",
    ),
    [busy, B] = useState(false);
  const latest = useRef(initial),
    saved = useRef<Attempt | null>(
      d.attempts.find((v) => v.id === initial.id) || null,
    ),
    queue = useRef(Promise.resolve()),
    timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Compare against the submitted revision as soon as the adapter acknowledges
  // it, including renders between publication and the save promise settling.
  const [submitting, setSubmitting] = useState<Attempt | null>(null);
  const persist = (next: Attempt) => {
    queue.current = queue.current
      .catch(() => {})
      .then(async () => {
        if (saved.current === next) return;
        if (local) setSubmitting(next);
        try {
          await save("attempts", next, saved.current);
          saved.current = next;
        } finally {
          if (local) setSubmitting(null);
        }
        if (latest.current === next)
          S(local ? "Saved on this device" : next.status === "Draft" ? "Draft saved" : "Saved");
      });
    return queue.current;
  };
  function cancel() {
    if (timer.current) clearTimeout(timer.current);
  }
  function update(p: Partial<Attempt>) {
    const next = { ...latest.current, ...p };
    A(next);
    latest.current = next;
    cancel();
    S(next.status === "Draft" ? "Saving draft…" : "Unsaved changes");
    if (next.status === "Draft")
      timer.current = setTimeout(
        () => void persist(next).catch((e) => S(local ? "Save failed — retry. " + e.message : e.message)),
        local ? 150 : 450,
      );
  }
  useEffect(() => {
    guard(async () => {
      if (completing.current) return false;
      cancel();
      if (
        latest.current.status === "Completed" &&
        latest.current !== saved.current
      )
        return confirm("Discard unsaved changes?");
      try {
        await persist(latest.current);
        return true;
      } catch (e) {
        S((e as Error).message);
        return confirm(
          "This draft could not be saved. Discard unsaved changes?",
        );
      }
    });
    function unload(e: BeforeUnloadEvent) {
      if (latest.current !== saved.current) {
        e.preventDefault();
        e.returnValue = "";
      }
    }
    function flush() {
      if (completing.current || latest.current.status !== "Draft" || latest.current === saved.current) return;
      cancel();
      void persist(latest.current).catch(e => S("Save failed — retry. " + e.message));
    }
    if (local) window.addEventListener("trackerPause", flush);
    window.addEventListener("beforeunload", unload);
    return () => {
      window.removeEventListener("trackerPause", flush);
      guard(null);
      cancel();
      window.removeEventListener("beforeunload", unload);
    };
  }, []);
  async function complete() {
    for (const field of document.querySelectorAll<HTMLInputElement>(
      ".mark input",
    )) {
      if (!field.reportValidity()) return;
    }
    cancel();
    completing.current = true;
    B(true);
    try {
      const next = {
        ...a,
        day: a.status === "Draft" && !a.day_override ? localDay() : a.day,
        status: "Completed",
      };
      await persist(next);
      latest.current = next;
      A(next);
      finish();
    } catch (e) {
      S((e as Error).message);
    } finally {
      completing.current = false;
      B(false);
    }
  }
  const p = d.papers.find((p) => p.id === a.paper),
    details = p && info(d, p),
    r = result(a, d),
    covered = a.rows.reduce((n, r) => n + (r.maximum || 0), 0);
  const paperKey = p && `${p.id}/${p.year}/${p.component}/${details?.c.name}/${details?.s.code}`;
  const subjectTopics = d.topics.filter(topic => topic.subject === details?.s.id);
  const loadedTopics = topicLoad?.paper === paperKey ? topicLoad : undefined;
  useEffect(() => {
    if (!syllabus || !p || !paperKey) return;
    let current = true;
    syllabus.forPaper(p.id).then(({topics}) => {
      if (current) setTopicLoad({ paper: paperKey, topics });
    }).catch((error: Error) => {
      if (current) setTopicLoad({ paper: paperKey, topics: null, error: error.message });
    });
    return () => { current = false; };
  }, [syllabus, p, paperKey, d.topics]);
  const current = d.attempts.find((x) => x.id === a.id);
  const stale = local && saved.current && local.changed(saved.current, current) &&
    (!submitting || local.changed(submitting, current));
  function row(i: number, patch: Partial<Row>) {
    update({ rows: latest.current.rows.map((r, j) => (i === j ? { ...r, ...patch } : r)) });
  }
  function num(
    label: string,
    value: number | null,
    fn: (n: number | null) => void,
    max?: number,
  ) {
    return (
      <Field label={label}>
        <input
          type="number"
          step={label.startsWith("Duration") ? 1 : "any"}
          required={!label.startsWith("Duration")}
          min="0"
          max={max ?? 100000}
          placeholder="—"
          value={value ?? ""}
          onChange={(e) =>
            fn(e.target.value === "" ? null : Number(e.target.value))
          }
        />
      </Field>
    );
  }
  return (
    <fieldset disabled={busy} className="mark">
      {stale && <p role="alert" className="error">This attempt changed or was deleted. Your edits are still here. Review the current record in Papers before continuing.</p>}
      <section className="panel">
        <div className={local ? "deviceMarkHeading" : "split"}>
          <h2>{details?.title ?? "Paper no longer available"}</h2>
          <small role="status">{status}</small>
        </div>
        <div className="form">
          <div className="two">
            <Field label="Attempt type">
              <Select
                label="Attempt type"
                items={pairs(["Full paper", "Topical practice"])}
                value={a.kind}
                onChange={(kind) => update({ kind })}
              />
            </Field>
            <Field label="Completion date">
              <input
                type="date"
                required
                value={
                  a.status === "Draft" && !a.day_override ? localDay() : a.day
                }
                onChange={(e) =>
                  update({ day: e.target.value, day_override: true })
                }
              />
            </Field>
          </div>
          <Field label="Marking mode">
            <Select
              label="Marking mode"
              value={a.mode}
              onChange={(mode) => update({ mode })}
              items={[
                ["Quick", "Quick totals"],
                ["Detailed", "Detailed · sum question marks"],
                ["Partial", "Partial tracking · enter overall totals"],
              ]}
            />
          </Field>
          {a.mode !== "Detailed" && (
            <div className="two">
              {num(
                "Total earned",
                a.earned,
                (earned) => update({ earned }),
                a.maximum ?? undefined,
              )}
              {num("Maximum marks", a.maximum, (maximum) =>
                update({ maximum }),
              )}
            </div>
          )}
          {a.mode !== "Quick" && (
            <>
              <h3>Question breakdown</h3>
              {a.rows.map((v, i) => (
                <div className="question" key={i}>
                  <div className="qgrid">
                    <Field label="Question">
                      <input
                        value={v.label}
                        maxLength={120}
                        placeholder="2(a)(i)"
                        onChange={(e) => row(i, { label: e.target.value })}
                      />
                    </Field>
                    {num(
                      "Earned",
                      v.earned,
                      (earned) => row(i, { earned }),
                      v.maximum ?? undefined,
                    )}
                    {num("Possible", v.maximum, (maximum) =>
                      row(i, { maximum }),
                    )}
                    <button
                      aria-label={"Remove question " + v.label}
                      onClick={() => {
                        if (confirm("Remove this question?"))
                          update({ rows: a.rows.filter((_, j) => j !== i) });
                      }}
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                  <div className="two">
                    <Field label="Primary topic">
                      <select
                        aria-label="Primary topic"
                        value={v.topic || ""}
                        onChange={(e) => row(i, { topic: e.target.value || null })}
                      >
                        <option value="">Untagged</option>
                        {markingTopicOptions(
                          d,
                          subjectTopics,
                          loadedTopics?.topics ?? null,
                          v.topic,
                          p?.year,
                        ).map(({ id, label, items }) => label ? (
                          <optgroup key={id} label={label}>
                            {items.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
                          </optgroup>
                        ) : items.map(([key, text]) => <option key={key} value={key}>{text}</option>))}
                      </select>
                      {syllabus && !loadedTopics && <small>Loading syllabus topics…</small>}
                      {loadedTopics?.error && <small role="alert">Syllabus filter unavailable. {loadedTopics.error}</small>}
                    </Field>
                    {local ? (
                      <Field label="Mistake category">
                        <input list="categories" maxLength={120} value={v.category || ""}
                          onChange={(e) => row(i, { category: e.target.value || null })} />
                      </Field>
                    ) : (
                      <ErrorTypeField category={v.category} onChange={category => row(i, { category })} />
                    )}
                  </div>
                  {local ? (
                    <Field label="Mistake note">
                      <input
                        maxLength={4000}
                        value={v.note ?? ""}
                        onChange={(e) => row(i, { note: e.target.value })}
                      />
                    </Field>
                  ) : (
                    <details className="questionNotes">
                      <summary>{v.note?.trim() ? "Notes added" : "Notes"}</summary>
                      <Field label="Notes">
                        <textarea
                          aria-label={`Notes for question ${v.label}`}
                          rows={3}
                          maxLength={4000}
                          value={v.note ?? ""}
                          onChange={(e) => row(i, { note: e.target.value })}
                        />
                      </Field>
                    </details>
                  )}
                </div>
              ))}
              <datalist id="categories">
                {["Conceptual error", "Careless error", "Time management"].map(
                  (v) => (
                    <option key={v}>{v}</option>
                  ),
                )}
              </datalist>
              <button
                onClick={() =>
                  update({
                    rows: [
                      ...a.rows,
                      {
                        label: String(a.rows.length + 1),
                        earned: null,
                        maximum: null,
                        topic: null,
                        category: null,
                        note: "",
                        resolved: false,
                      },
                    ],
                  })
                }
              >
                <Plus />
                Add question
              </button>
            </>
          )}
          {a.mode === "Partial" && (
            <small>
              Question coverage · {covered} / {a.maximum ?? "—"} marks
            </small>
          )}
          <div className="two">
            {num(
              "Duration (minutes)",
              a.duration,
              (duration) => update({ duration }),
              10080,
            )}
            <Field label="Attempt notes">
              <textarea
                value={a.notes}
                maxLength={4000}
                onChange={(e) => update({ notes: e.target.value })}
              />
            </Field>
          </div>
        </div>
      </section>
      {p && a.kind === "Full paper" && (
        <section className="panel">
          <ThresholdLookup
            paper={a.paper}
            threshold={d.thresholds.find((t) => t.paper === a.paper)}
            markedMaximum={r.maximum}
            automatic
          />
        </section>
      )}
      <section className="panel split">
        <div>
          <h2>
            {percent(r.pct)} · Grade {r.grade ?? "N/A"}
          </h2>
          <small>
            {r.earned ?? "—"} / {r.maximum ?? "—"} marks ·{" "}
            {a.kind === "Topical practice"
              ? "Topical practice"
              : "Component result"}
          </small>
        </div>
        <div className="actions">
          {a.status === "Draft" && (
            <button
              onClick={() => {
                cancel();
                void persist(a).catch((e) => S(e.message));
              }}
            >
              <Disk />
              Save draft
            </button>
          )}
          <button className="primary" onClick={() => void complete()}>
            <Check />
            {a.status === "Draft" ? "Complete attempt" : "Save changes"}
          </button>
        </div>
      </section>
    </fieldset>
  );
}

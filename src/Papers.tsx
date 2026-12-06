import { PaperDeletion } from "./PaperDeletion";
import { ThresholdLookup } from "./ThresholdLookup";
import { useState } from "react";
import {
  Search,
  Plus,
  Trash2,
  Pencil,
  Paperclip,
  SlidersHorizontal,
  Files,
} from "lucide-react";
import {
  type DB,
  type Paper,
  type Attempt,
  type Save,
  type Remove,
  api,
  info,
  result,
  blank,
  dateText,
  percent,
} from "./data";
import { Select, Empty, Modal, pairs } from "./ui";
import { Editor } from "./Catalog";
export function Papers({
  d,
  save,
  remove,
  edit,
  reload,
  paperDeleted,
}: {
  d: DB;
  save: Save;
  remove: Remove;
  edit: (a: Attempt) => void;
  reload: () => Promise<void>;
  paperDeleted: (paper: string) => void;
}) {
  const [q, Q] = useState(""),
    [filters, F] = useState<Record<string, string>>({}),
    [detail, D] = useState(""),
    [editor, E] = useState<Paper | null | false>(false),
    [more, M] = useState(false),
    [role, R] = useState("Question paper"),
    [msg, G] = useState(""),
    [deleting, setDeleting] = useState(false),
    [manual, setManual] = useState<{ paper: string; source?: string }>();
  const selected = d.papers.find((p) => p.id === detail);
  const visible = d.papers.filter((p) => {
    const { s, c, title } = info(d, p),
      attempts = d.attempts.filter((a) => a.paper === p.id),
      f = filters;
    return (
      title.toLowerCase().includes(q.toLowerCase()) &&
      (!f.Subject || s.name === f.Subject) &&
      (!f.Component || c.name === f.Component) &&
      (!f.Stage || c.stage === f.Stage) &&
      (!f.Year || p.year === Number(f.Year)) &&
      (!f.Variant || c.variant === f.Variant) &&
      (!f.Session || p.session === f.Session) &&
      ((!f.Status && !f.Grade) ||
        (f.Status === "Unattempted" && !attempts.length && !f.Grade) ||
        attempts.some(
          (a) =>
            (!f.Status || a.status === f.Status) &&
            (!f.Grade ||
              (a.status === "Completed" &&
                (result(a, d).grade ?? "N/A") === f.Grade)),
        ))
    );
  });
  function filter(label: string, items: string[]) {
    return (
      <Select
        key={label}
        value={filters[label] || ""}
        all={label}
        label={label}
        onChange={(s) => F({ ...filters, [label]: s })}
        items={pairs([...new Set(items)])}
      />
    );
  }
  return (
    <>
      <section className="panel">
        <div className="split">
          <h2>
            <Files />
            Paper library
          </h2>
          <button className="primary" onClick={() => E(null)}>
            <Plus />
            Add paper
          </button>
        </div>
        <div className="search">
          <Search size={17} />
          <input
            aria-label="Search papers"
            value={q}
            onChange={(e) => Q(e.target.value)}
            placeholder="Search papers by subject, code or session…"
          />
        </div>
        <div className="filters">
          {filter(
            "Subject",
            d.subjects.map((s) => s.name),
          )}
          {filter(
            "Year",
            d.papers.map((p) => String(p.year)),
          )}
          {filter("Session", ["Feb/Mar", "May/Jun", "Oct/Nov"])}
          <button onClick={() => M(!more)}>
            <SlidersHorizontal />
            Filters
          </button>
          {more && [
            filter(
              "Component",
              d.components.map((c) => c.name),
            ),
            filter(
              "Variant",
              d.components.map((c) => c.variant),
            ),
            filter("Stage", ["AS", "A2"]),
            filter("Status", ["Unattempted", "Draft", "Completed"]),
            filter("Grade", [..."ABCDEU", "N/A"]),
          ]}
          {(q || Object.values(filters).some(Boolean)) && (
            <button
              onClick={() => {
                F({});
                Q("");
              }}
            >
              Clear
            </button>
          )}
        </div>
        {visible.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  {[
                    "Paper",
                    "Subject",
                    "Session",
                    "Stage",
                    "Attempts",
                    "Latest result",
                  ].map((v) => (
                    <th key={v}>{v}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visible.map((p) => {
                  const { code, s, c } = info(d, p),
                    a = d.attempts
                      .filter((a) => a.paper === p.id)
                      .sort((a, b) => a.day.localeCompare(b.day)),
                    last = a.at(-1);
                  return (
                    <tr key={p.id}>
                      <td>
                        <button
                          className="link"
                          onClick={() => {
                            D(p.id);
                            G("");
                          }}
                        >
                          {code}
                        </button>
                      </td>
                      <td>{s.name}</td>
                      <td>
                        {p.session} {p.year}
                      </td>
                      <td>{c.stage}</td>
                      <td>{a.length}</td>
                      <td>
                        {last
                          ? last.status === "Draft"
                            ? "Draft"
                            : percent(result(last, d).pct) +
                              " · " +
                              (result(last, d).grade ?? "N/A")
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty
            title={
              d.papers.length ? "No matching papers" : "Your library is ready"
            }
          >
            {d.papers.length
              ? "Adjust the filters to find a paper."
              : "Add your first past paper to track attempts and retakes."}
          </Empty>
        )}
      </section>
      {selected && editor === false && !deleting && !manual && (
        <Modal title={info(d, selected).title} close={() => D("")}>
          <div className="form">
            <div className="actions">
              <button
                className="primary"
                onClick={() => edit(blank(selected.id))}
              >
                <Plus />
                New attempt
              </button>
              <button onClick={() => E(selected)}>
                <Pencil />
                Edit paper
              </button>
              <button onClick={() => setDeleting(true)}>
                <Trash2 />
                Delete paper
              </button>
            </div>
            <ThresholdLookup
              paper={selected.id}
              threshold={d.thresholds.find((t) => t.paper === selected.id)}
              review={(source) => setManual({ paper: selected.id, source })}
            />
            <h3>Attempts & question breakdown</h3>
            {d.attempts
              .filter((a) => a.paper === detail)
              .map((a) => (
                <div key={a.id} className="question">
                  <div className="split">
                    <b>
                      {dateText(a.day)} · {a.status}
                    </b>
                    <div className="actions">
                      <button onClick={() => edit(a)}>Open</button>
                      <button
                        aria-label="Delete attempt"
                        onClick={() =>
                          void remove("attempts", a).catch(() => {})
                        }
                      >
                        <Trash2 size={15} />
                      </button>
                    </div>
                  </div>
                  <p>
                    {a.kind} · {percent(result(a, d).pct)} · Grade{" "}
                    {a.status === "Completed"
                      ? (result(a, d).grade ?? "N/A")
                      : "pending"}
                  </p>
                  {a.notes && <p>{a.notes}</p>}
                  {a.mode !== "Quick" &&
                    a.rows.map((r, i) => (
                      <small className="listRow" key={i}>
                        Q{r.label} · {r.earned ?? "—"}/{r.maximum ?? "—"} ·{" "}
                        {r.category} {r.note}
                      </small>
                    ))}
                </div>
              ))}
            {!d.attempts.some((a) => a.paper === detail) && (
              <p className="sub">No attempts recorded.</p>
            )}
            <h3>
              <Paperclip size={16} />
              Local PDFs
            </h3>
            {d.attachments
              .filter((a) => a.paper === detail)
              .map((a) => (
                <div className="listRow" key={a.id}>
                  <a href={"/api/pdf/" + a.id}>
                    {a.role} · {a.name}
                  </a>
                  <button
                    aria-label="Remove attachment"
                    onClick={() =>
                      void remove("attachments", a).catch(() => {})
                    }
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            <Select
              label="Attachment role"
              value={role}
              onChange={R}
              items={pairs(["Question paper", "Mark scheme", "Completed work"])}
            />
            <input
              type="file"
              aria-label="Attach PDF"
              accept="application/pdf"
              onChange={async (e) => {
                const f = e.target.files?.[0];
                if (!f) return;
                G("Uploading…");
                try {
                  await api(
                    "pdf/" +
                      detail +
                      "?" +
                      new URLSearchParams({ name: f.name, role }),
                    { method: "POST", body: f },
                  );
                  await reload();
                  G("Attached");
                } catch (err) {
                  G((err as Error).message);
                }
              }}
            />
            <output>{msg}</output>
          </div>
        </Modal>
      )}
      {selected && deleting && (
        <PaperDeletion
          paper={selected.id}
          title={info(d, selected).title}
          close={() => setDeleting(false)}
          deleted={() => {
            D("");
            setDeleting(false);
            paperDeleted(selected.id);
          }}
        />
      )}
      {manual && (
        <Editor
          d={d}
          k="thresholds"
          save={save}
          defaults={manual}
          close={() => setManual(undefined)}
        />
      )}
      {editor !== false && (
        <Editor
          d={d}
          k="papers"
          item={editor || undefined}
          save={save}
          close={() => E(false)}
          done={D}
        />
      )}
    </>
  );
}

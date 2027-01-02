import { AppearanceChoices } from "./Appearance";
import "./settings.css";
import { Pairing } from "./Pairing";
import { LocalTransfer } from "./LocalTransfer";
import { useServices } from "./Services";
import type { ImportFormat, SyllabusService } from "./repository";
import { AutomaticThresholdSetting } from "./ThresholdLookup";
import { SyllabusSetup } from "./SyllabusSetup";
import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import {
  Plus,
  Pencil,
  Trash2,
  ChevronRight,
  BookOpen,
  Layers,
  Tags,
  CalendarDays,
  GraduationCap,
  Archive,
  Download,
  Folder,
  Monitor,
} from "lucide-react";
import {
  type DB,
  type WorkspaceInfo,
  type Table,
  type Entity,
  type Save,
  type Remove,
  info,
  id,
  localDay,
  compareTopics,
  historicalTopic,
  topicLabel,
} from "./data";
import { Modal, Field, Empty } from "./ui";
type CatalogTable =
  "subjects" | "components" | "topics" | "exams" | "thresholds" | "papers";
const singular = {
  subjects: "subject",
  components: "component",
  topics: "topic",
  exams: "exam date",
  thresholds: "threshold set",
  papers: "paper",
};
function isDisabledPractical(d: DB, component: DB["components"][number]) {
  return component.name === "3" && d._practicalTracking?.[component.subject] === false;
}

export function describe(d: DB, k: Table, r: Entity): string {
  switch (k) {
    case "papers":
      return info(d, r as DB["papers"][number]).title;
    case "thresholds": {
      const t = r as DB["thresholds"][number];
      return (
        info(
          d,
          d.papers.find((p) => p.id === t.paper)!,
        ).title +
        " · " +
        (t.verified ? "Verified" : "Unverified")
      );
    }
    case "components": {
      const c = r as DB["components"][number];
      return (
        d.subjects.find((s) => s.id === c.subject)?.name +
        " · " +
        c.name +
        c.variant +
        " · " +
        c.stage
      );
    }
    case "subjects":
      return "code" in r ? r.code + " · " + r.name : "";
    case "topics":
      return topicLabel(d, r as DB["topics"][number], true);
    case "exams": {
      const e = r as DB["exams"][number];
      return e.name + " · " + e.day;
    }
    default:
      return "";
  }
}
export function Editor({
  d,
  k,
  item,
  save,
  close,
  done,
  defaults,
}: {
  d: DB;
  k: CatalogTable;
  item?: Entity;
  save: Save;
  close: () => void;
  done?: (uid: string) => void;
  defaults?: { paper?: string; source?: string; subject?: string };
}) {
  const { local, syllabus } = useServices();
  const [subjectNames, setSubjectNames] = useState<Record<string, string>>({});
  const [preset, setPreset] = useState("");
  useEffect(() => {
    if (!syllabus || k !== "subjects" || item) return;
    let current = true;
    syllabus.options().then(({ names }) => {
      if (current) setSubjectNames(names ?? {});
    }).catch(() => {
      // The ordinary subject fields still work if the catalogue cannot load.
    });
    return () => { current = false; };
  }, [syllabus, k, item]);
  const availableSubjects = Object.entries(subjectNames)
    .filter(([code]) => !d.subjects.some(subject => subject.code === code))
    .sort(([, a], [, b]) => a.localeCompare(b));
  const stale = local && item && local.changed(item,d[k].find(x=>x.id===item.id));
  const paperComponents = item ? d.components : d.components.filter(component => !isDisabledPractical(d, component));
  const prev: Record<string, unknown> = Object.fromEntries(
      Object.entries(item || defaults || {}),
    ),
    [sub, S] = useState(String(prev.subject || d.subjects[0]?.id || "")),
    [newComp, N] = useState(!paperComponents.length),
    [err, E] = useState(""),
    [busy, B] = useState(false);
  function input(label: string, name: string, def = "", type = "text") {
    return (
      <Field label={label}>
        <input
          name={name}
          type={type}
          defaultValue={String(prev[name] ?? def)}
          required
          maxLength={name === "source" ? 2048 : 120}
          min={name === "year" ? 1950 : undefined}
          max={name === "year" ? 2200 : undefined}
        />
      </Field>
    );
  }
  function select(label: string, name: string, items: [string, string][]) {
    return (
      <Field label={label}>
        <select
          name={name}
          defaultValue={prev[name] == null ? undefined : String(prev[name])}
          required
        >
          {items.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      </Field>
    );
  }
  const componentFields = (
    <>
      <Field label="Subject">
        <select required value={sub} onChange={(e) => S(e.target.value)}>
          {d.subjects.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.code}
            </option>
          ))}
        </select>
      </Field>
      <div className="two">
        {input("Component number", "name")}
        {input("Variant", "variant")}
      </div>
      {select("Stage", "stage", [
        ["AS", "AS"],
        ["A2", "A2"],
      ])}
    </>
  );
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    B(true);
    E("");
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<
        string,
        string
      >,
      uid = item?.id || id();
    try {
      let data: Entity;
      let componentToAdd: DB["components"][number] | undefined;
      switch (k) {
        case "subjects":
          data = { id: uid, name: f.name, code: f.code };
          break;
        case "topics":
          data = {
            id: uid,
            name: f.name,
            subject: f.subject,
            version: f.version,
          };
          break;
        case "exams":
          data = { id: uid, name: f.name, subject: f.subject, day: f.day };
          break;
        case "components":
          data = {
            id: uid,
            name: f.name,
            variant: f.variant,
            subject: sub,
            stage: f.stage,
          };
          break;
        case "papers": {
          let component = f.component;
          if (newComp) {
            const match = d.components.find(
              (c) =>
                c.subject === sub &&
                c.name === f.name.trim() &&
                c.variant === f.variant.trim(),
            );
            if (match && match.stage !== f.stage)
              throw Error("This variant already exists with a different stage");
            component = match?.id || id();
            if (!match)
              componentToAdd = {
                id: component,
                name: f.name,
                variant: f.variant,
                subject: sub,
                stage: f.stage,
              };
          }
          data = {
            id: uid,
            component,
            year: Number(f.year),
            session: f.session,
          };
          break;
        }
        case "thresholds":
          data = {
            id: uid,
            paper: f.paper,
            source: f.source,
            provenance: f.provenance,
            verified: !!f.verified,
            maximum: f.maximum ? Number(f.maximum) : null,
            bounds: Object.fromEntries(
              [..."ABCDE"]
                .filter((g) => f[g] !== "")
                .map((g) => [g, Number(f[g])]),
            ),
          };
          break;
      }
      if (componentToAdd && local) {
        await local.saveWithComponent(componentToAdd, data, item || null);
      } else {
        if (componentToAdd) await save("components", componentToAdd);
        await save(k, data, item || null);
      }
      close();
      done?.(uid);
    } catch (err) {
      E(String((err as Error).message));
    } finally {
      B(false);
    }
  }
  return (
    <Modal title={(item ? "Edit " : "Add ") + singular[k]} close={close}>
      <form onSubmit={submit} className="form">
        {k === "subjects" && (
          <>
            {availableSubjects.length > 0 && !item && (
              <Field label="Supported subject">
                <select value={preset} onChange={event => setPreset(event.target.value)}>
                  <option value="">Enter a subject manually</option>
                  {availableSubjects.map(([code, name]) => (
                    <option key={code} value={code}>{name} ({code})</option>
                  ))}
                </select>
              </Field>
            )}
            <div className="form" key={preset}>
              {input("Subject name", "name", subjectNames[preset])}
              {input("Syllabus code", "code", preset)}
            </div>
          </>
        )}
        {k === "components" && componentFields}
        {(k === "topics" || k === "exams") && (
          <>
            {select(
              "Subject",
              "subject",
              d.subjects.map((s) => [s.id, s.name]),
            )}
            {input(k === "topics" ? "Topic name" : "Exam name", "name")}
            {k === "topics"
              ? input("Syllabus version", "version")
              : input("Exam date", "day", localDay(), "date")}
          </>
        )}
        {k === "papers" && (
          <>
            {paperComponents.length > 0 && (
              <label>
                <input
                  type="checkbox"
                  checked={newComp}
                  onChange={(e) => N(e.target.checked)}
                />{" "}
                Configure a new component / variant
              </label>
            )}
            {newComp
              ? componentFields
              : select(
                  "Subject and component",
                  "component",
                  paperComponents.map((c) => [c.id, describe(d, "components", c)]),
                )}
            <div className="two">
              {input(
                "Exam year",
                "year",
                String(new Date().getFullYear()),
                "number",
              )}
              {select("Session", "session", [
                ["Feb/Mar", "Feb/Mar"],
                ["May/Jun", "May/Jun"],
                ["Oct/Nov", "Oct/Nov"],
              ])}
            </div>
          </>
        )}
        {k === "thresholds" && (
          <>
            {select(
              "Exact paper and variant",
              "paper",
              d.papers.map((p) => [p.id, info(d, p).title]),
            )}
            {input("Official source URL or document reference", "source")}
            {input("Provenance (edition, page or table)", "provenance")}
            <p className="sub">
              Enter raw mark boundaries. Leave unavailable grades blank.
            </p>
            <Field label="Official raw maximum (optional)">
              <input
                name="maximum"
                type="number"
                min="1"
                max="100000"
                step="any"
                defaultValue={String(prev.maximum ?? "")}
              />
            </Field>
            <div className="boundary">
              {[..."ABCDE"].map((g) => (
                <Field key={g} label={g}>
                  <input
                    name={g}
                    type="number"
                    min="0"
                    step="any"
                    defaultValue={
                      (item && "bounds" in item ? item.bounds[g] : undefined) ??
                      ""
                    }
                  />
                </Field>
              ))}
            </div>
            <label>
              <input
                name="verified"
                type="checkbox"
                defaultChecked={prev.verified === true}
              />{" "}
              I verified these boundaries against the source.
            </label>
          </>
        )}
        {stale && <p role="alert">This record changed or was deleted. Review your changes and reopen the current record.</p>}
        {err && <p role="alert">{err}</p>}
        <button className="primary" disabled={busy}>
          {busy ? "Saving…" : "Save " + singular[k]}
        </button>
      </form>
    </Modal>
  );
}
function Transfer() {
  const { local } = useServices();
  return local ? <LocalTransfer files={local} /> : <BrowserTransfer />;
}
function BrowserTransfer() {
  const { transfer } = useServices();
  const [fmt, F] = useState<ImportFormat>("csv"),
    [file, S] = useState<File | null>(null),
    [preview, P] = useState(""),
    [recoveries, setRecoveries] = useState(0),
    [error, E] = useState(""),
    [busy, B] = useState(false);
  async function load(apply: boolean) {
    if (!file || busy) return;
    if (
      apply &&
      !confirm(
        fmt === "json"
          ? "Replace all tracker data with this backup? A pre-restore backup will be saved."
          : recoveries
            ? `Import these records and recover ${recoveries} previously deleted record(s) with their original IDs?`
            : "Import these records?",
      )
    )
      return;
    B(true);
    try {
      if (apply) {
        await transfer.applyImport(fmt, file);
        P("");
        E("Import complete.");
      } else {
        const stats = await transfer.previewImport(fmt, file);
        setRecoveries(stats.recoveries ?? 0);
        P(
          Object.entries(stats)
            .map(([k, v]) =>
              k === "recoveries" ? "Previously deleted records to recover: " + v : k + ": " + v,
            )
            .join(" · "),
        );
        E("");
      }
    } catch (e) {
      E((e as Error).message);
      P("");
    } finally {
      B(false);
    }
  }
  return (
    <div className="form">
      <div className="actions">
        <a className="button" href={transfer.exportUrl("csv")}>
          <Download />
          Export CSV
        </a>
        <a className="button" href={transfer.exportUrl("json")}>
          <Archive />
          Full backup
        </a>
      </div>
      <p className="sub">
        CSV transfers structured records and thresholds. Full backups also
        include PDF attachments. Restore replaces the current workspace.
      </p>
      <fieldset disabled={busy}>
        <Field label="Import format">
          <select
            value={fmt}
            onChange={(e) => {
              F(e.target.value as ImportFormat);
              S(null);
              P("");
              E("");
            }}
          >
            <option value="csv">Record CSV · merge</option>
            <option value="thresholds">
              Threshold CSV · exact paper match
            </option>
            <option value="json">Full backup · restore</option>
          </select>
        </Field>
        {fmt === "thresholds" && (
          <p className="sub">
            Required CSV header (leave unavailable grades blank)
            <br />
            <code>
              syllabus,year,session,component,variant,source,provenance,verified,A,B,C,D,E
            </code>
          </p>
        )}
        <input
          key={fmt}
          aria-label="Import file"
          type="file"
          accept={fmt === "json" ? ".json" : ".csv"}
          onChange={(e) => {
            S(e.target.files?.[0] || null);
            P("");
            E("");
          }}
        />
      </fieldset>
      <div className="actions">
        <button disabled={!file || busy} onClick={() => void load(false)}>
          Preview import
        </button>
        {preview && (
          <button
            className="primary"
            disabled={busy}
            onClick={() => void load(true)}
          >
            Confirm {fmt !== "json" ? "import" : "restore"}
          </button>
        )}
      </div>
      <output>{busy ? "Checking file…" : error || preview}</output>
    </div>
  );
}
function PracticalTracking({ subject, enabled, epoch, service }: {
  subject: DB["subjects"][number];
  enabled: boolean;
  epoch: string;
  service: SyllabusService;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function change() {
    setBusy(true);
    setError("");
    try {
      await service.setPractical(subject.id, epoch, !enabled);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <div>
    <div className="listRow">
      <span>{subject.name} · Paper 3 practical tracking</span>
      <button disabled={busy} onClick={() => void change()}
        aria-label={`${enabled ? "Disable" : "Enable"} ${subject.name} Paper 3`}>
        {busy ? "Saving…" : enabled ? "Disable Paper 3" : "Enable Paper 3"}
      </button>
    </div>
    {error && <p className="error" role="alert">{error}</p>}
  </div>;
}

function WorkspaceNameForm({ info, rename }: {
  info: WorkspaceInfo;
  rename: (epoch: string, name: string | null) => Promise<void>;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const value = draft ?? info.customName ?? "";

  async function save(name: string | null) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await rename(info.epoch, name);
      setDraft(null);
      setMessage(name === null ? "Using the folder name." : "Workspace name saved.");
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <form className="form workspaceNameForm" onSubmit={event => {
    event.preventDefault();
    if (value.trim()) void save(value.trim());
  }}>
    <Field label="Display name">
      <input value={value} maxLength={80} disabled={busy} placeholder={info.name}
        onChange={event => { setDraft(event.target.value); setMessage(""); setError(""); }} />
    </Field>
    <p className="sub">The display name appears in the sidebar. Your workspace files stay in this folder.</p>
    <div className="actions">
      <button className="primary" disabled={busy || !value.trim() || value.trim() === info.customName}>Save name</button>
      {info.customName && <button type="button" disabled={busy} onClick={() => void save(null)}>Use folder name</button>}
    </div>
    <div><b>Workspace directory</b><code className="workspaceDirectory">{info.directory}</code></div>
    {error && <p role="alert">{error}</p>}
    {message && <p role="status">{message}</p>}
  </form>;
}

const settingsGroups = [
  ["subjects", "Subjects", "Syllabus codes and subject names", BookOpen],
  ["components", "Components & variants", "Paper components and AS / A2 stage", Layers],
  ["topics", "Syllabus topics", "Manage syllabus topics and custom tags", Tags],
  ["thresholds", "Grade thresholds", "Verified boundaries for individual papers", GraduationCap],
  ["exams", "Exam countdowns", "Upcoming exam dates", CalendarDays],
  ["transfer", "Backup & data transfer", "Export, import and restore your workspace", Archive],
] as const;
const desktopTabs = [
  ["appearance", "Appearance", "Choose how CIE Tracker looks.", Monitor],
  ...settingsGroups.slice(0, -1),
  ["workspace", "Workspace", "Name your local workspace.", Folder],
  settingsGroups[5],
] as const;

function useSettingsSubject(subjects: DB["subjects"]) {
  const [selected, setSelected] = useState(subjects[0]?.id);
  const subject = subjects.find(row => row.id === selected) ?? subjects[0];
  if (selected !== subject?.id) setSelected(subject?.id);
  return [subject, setSelected] as const;
}

function SettingsSubjectSelector({ subjects, value, onChange }: {
  subjects: DB["subjects"];
  value: string;
  onChange: (subject: string) => void;
}) {
  return <div className="settingsSubjectFilter">
    <Field label="Subject">
      <select value={value} onChange={event => onChange(event.target.value)}>
        {subjects.map(row => <option key={row.id} value={row.id}>{row.name} · {row.code}</option>)}
      </select>
    </Field>
  </div>;
}

export function Settings({
  d, save, remove, reopenSetup,
}: {
  d: DB;
  save: Save;
  remove: Remove;
  reopenSetup?: () => void;
}) {
  const { pairing, syllabus, renameWorkspace, saveAppearance } = useServices();
  const desktop = !!saveAppearance;
  const [section, setSection] = useState(desktop ? "appearance" : "");
  const [visited, setVisited] = useState(() => new Set(["appearance"]));
  const [editor, setEditor] = useState<{ k: CatalogTable; item?: Entity; defaults?: { subject: string } } | null>(null);
  const [setupSubject, setSetupSubject] = useState<string>();
  const subject = d.subjects.find(row => row.id === setupSubject);
  const practicalSubjects = d.subjects.filter(row => d._practicalTracking?.[row.id] !== undefined);
  const [componentSubject, setComponentSubject] = useSettingsSubject(d.subjects);
  const [topicSubject, setTopicSubject] = useSettingsSubject(d.subjects);

  function openTab(key: string) {
    setSection(key);
    setVisited(previous => previous.has(key) ? previous : new Set(previous).add(key));
  }

  function moveTab(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const count = desktopTabs.length;
    const next = event.key === "ArrowRight" ? (index + 1) % count
      : event.key === "ArrowLeft" ? (index + count - 1) % count
      : event.key === "Home" ? 0 : event.key === "End" ? count - 1 : null;
    if (next === null) return;
    event.preventDefault();
    const key = desktopTabs[next][0];
    openTab(key);
    document.getElementById(`settings-tab-${key}`)?.focus();
  }

  function sectionContent(k: typeof desktopTabs[number][0], title: string) {
    if (k === "appearance") return <AppearanceChoices />;
    if (k === "workspace") return <>
      {d._workspace && renameWorkspace && <WorkspaceNameForm info={d._workspace} rename={renameWorkspace} />}
      {pairing && <details><summary>Device pairing</summary><Pairing run={pairing} /></details>}
    </>;
    if (k === "transfer") return <Transfer />;
    const filtered = desktop && (k === "components" || k === "topics");
    const selectedSubject = k === "topics" ? topicSubject : componentSubject;
    const topics = k === "topics" ? d.topics
      .filter(topic => !filtered || topic.subject === selectedSubject?.id)
      .sort((a, b) => compareTopics(d, a, b)) : [];
    const historicalTopics = topics.filter(topic => historicalTopic(d, topic.id));
    const rows = k === "topics" ? topics.filter(topic => !historicalTopic(d, topic.id))
      : k === "components" && filtered ? d.components.filter(row => row.subject === selectedSubject?.id)
      : d[k];

    return <>
      {k === "subjects" && reopenSetup && <button onClick={reopenSetup}>Start subject setup</button>}
      {k === "thresholds" && <AutomaticThresholdSetting />}
      {k === "components" && syllabus && d._onboarding && practicalSubjects.length > 0 && <>
        <p className="sub">Disabled Paper 3 presets are excluded from the Add Paper selector. Existing papers and attempts remain available.</p>
        {practicalSubjects.map(row => <PracticalTracking key={row.id} subject={row}
          enabled={!!d._practicalTracking?.[row.id]} epoch={d._onboarding!.epoch} service={syllabus} />)}
      </>}
      {filtered && selectedSubject && <>
        <SettingsSubjectSelector subjects={d.subjects} value={selectedSubject.id}
          onChange={k === "topics" ? setTopicSubject : setComponentSubject} />
        {k === "topics" && <p className="sub" role="status">{topics.length} {topics.length === 1 ? "topic" : "topics"}</p>}
      </>}
      {rows.map(r => {
        const label = filtered && k === "components" && "variant" in r
          ? `${r.name}${r.variant} · ${r.stage}`
          : filtered && k === "topics" && "version" in r
            ? topicLabel(d, r, false)
            : describe(d, k, r);
        const disabled = k === "components" && "variant" in r && isDisabledPractical(d, r);
        return <div className="listRow" key={r.id}>
          {disabled ? <span className="disabledComponent">
            <span>{label}</span><span className="disabledComponentBadge">Disabled</span>
          </span> : <span>{label}</span>}
          <div className="actions">
            {k === "subjects" && syllabus && <button onClick={() => setSetupSubject(r.id)}>Set up syllabus</button>}
            <button aria-label={"Edit " + label} onClick={() => setEditor({ k, item: r })}><Pencil size={15} /></button>
            <button aria-label={"Delete " + label} onClick={() => void remove(k, r).catch(() => {})}><Trash2 size={15} /></button>
          </div>
        </div>;
      })}
      {k === "subjects" && syllabus && subject && (
        <SyllabusSetup key={subject.id} subject={subject} service={syllabus} close={() => setSetupSubject(undefined)} />
      )}
      {k === "topics" && historicalTopics.length > 0 && <details>
        <summary>Historical syllabus tags</summary>
        <p className="sub">Existing question tags are kept. New questions use the current syllabus topics.</p>
        <ul>{historicalTopics.map(topic => <li key={topic.id}>{topicLabel(d, topic, !filtered, undefined, true)}</li>)}</ul>
      </details>}
      {!rows.length && <Empty title={filtered
        ? !selectedSubject ? "No enabled subjects"
          : k === "topics" ? "No topics for this subject" : "No components for this subject"
        : "No " + title.toLowerCase() + " yet"}>
        {filtered && !selectedSubject ? "Enable a subject in Settings → Subjects."
          : filtered && k === "topics" && historicalTopics.length > 0 ? "Historical tags are listed above."
          : k === "subjects" && syllabus ? "Choose Add subject to enable a Cambridge syllabus." : undefined}
      </Empty>}
      <button disabled={(filtered && !selectedSubject) || (k === "thresholds" && !d.papers.length)}
        onClick={() => setEditor({ k, defaults: filtered && selectedSubject ? { subject: selectedSubject.id } : undefined })}>
        <Plus /> Add {singular[k]}
      </button>
      {k === "thresholds" && !d.papers.length && <p className="sub">Add a paper to enter its thresholds.</p>}
    </>;
  }

  return <>
    {desktop ? <div className="desktopSettings">
      <div className="settingsTabs" role="tablist" aria-label="Settings sections">
        {desktopTabs.map(([key, title, , Icon], index) => (
          <button key={key} type="button" role="tab" id={`settings-tab-${key}`}
            aria-controls={`settings-panel-${key}`} aria-selected={section === key}
            tabIndex={section === key ? 0 : -1} onClick={() => openTab(key)}
            onKeyDown={event => moveTab(event, index)}>
            <Icon aria-hidden="true" /> {title}
          </button>
        ))}
      </div>
      {desktopTabs.map(([key, title, description]) => <section key={key}
        id={`settings-panel-${key}`} className="panel settingsPanel" role="tabpanel"
        aria-labelledby={`settings-tab-${key}`} tabIndex={0} hidden={section !== key}>
        {visited.has(key) && <>
          <div className="settingsSectionHeading"><h2>{title}</h2><p className="sub">{description}</p></div>
          {sectionContent(key, title)}
        </>}
      </section>)}
    </div> : <div className="settings">
      {pairing && <section className="panel">
        <button className="settingRow" aria-expanded={section === "pairing"}
          onClick={() => setSection(section === "pairing" ? "" : "pairing")}>
          <Layers /><span><b>Device pairing</b><small>Private DEV laptop · initial snapshot only</small></span><ChevronRight />
        </button>
        {section === "pairing" && <Pairing run={pairing} />}
      </section>}
      {settingsGroups.map(([key, title, description, Icon]) => <section className="panel" key={key}>
        <button className="settingRow" aria-expanded={section === key} onClick={() => setSection(section === key ? "" : key)}>
          <Icon /><span><b>{title}</b><small>{description}</small></span><ChevronRight />
        </button>
        {section === key && <div className="expanded">{sectionContent(key, title)}</div>}
      </section>)}
    </div>}
    {editor && <Editor d={d} {...editor} save={save} close={() => setEditor(null)}
      done={syllabus && editor.k === "subjects" && !editor.item ? setSetupSubject : undefined} />}
  </>;
}

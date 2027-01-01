import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft, ArrowRight, Atom, Brain, BriefcaseBusiness, ChartNoAxesColumnIncreasing,
  Check, Circle, CodeXml, FlaskConical, GraduationCap, Infinity as InfinityIcon,
  Pi, Sprout,
} from "lucide-react";
import type { OnboardingService, SetupCatalogue, SetupStage } from "./repository";
import { carryForwardPapers, eligibleYears, papersFor, setupSelection, stageLabels, type SubjectDraft } from "./onboardingChoices";
import { AppearanceChoices } from "./Appearance";
import "./onboarding.css";

const subjectIcons = new Map<string, typeof Pi>([
  ["9709", Pi], ["9231", InfinityIcon], ["9702", Atom], ["9701", FlaskConical],
  ["9618", CodeXml], ["9700", Sprout], ["9708", ChartNoAxesColumnIncreasing],
  ["9609", BriefcaseBusiness], ["9990", Brain],
]);
const visualOrder = [...subjectIcons.keys()];
const phases = [
  ["Appearance", "Choose how it looks"],
  ["Subjects", "Choose what you study"],
  ["Configure", "Set exam details"],
  ["Finish", "Set up your workspace"],
];
const initialDraft: SubjectDraft = { stage: "AS", papers: {} };
const paperLabel = (papers: number[]) => papers.map(paper => `Paper ${paper}`).join(" + ");
const seriesLabel = (series: string) => series === "Feb/Mar" ? "Feb/Mar (India)" : series;

function SubjectIcon({ code }: { code: string }) {
  const Icon = subjectIcons.get(code) ?? GraduationCap;
  return <span className="setupSubjectIcon"><Icon size={19} aria-hidden="true" /></span>;
}

function ConfigureSubject({ subject, draft, update, busy, minimumYear }: {
  subject: SetupCatalogue[string];
  draft: SubjectDraft;
  update: (draft: SubjectDraft) => void;
  busy: boolean;
  minimumYear: number;
}) {
  const years = eligibleYears(subject, minimumYear);
  const year = years.find(value => value === draft.year);
  const edition = subject.years[year ?? 0];
  const activeDraft = { ...draft, year };
  const papers = papersFor(subject, activeDraft);
  const routes = edition?.routes[draft.stage] ?? [];
  const carried = carryForwardPapers(subject, activeDraft);
  return <fieldset className="setupFields" disabled={busy}>
    <legend className="sr-only">Exam details</legend>
    <div className="setupFieldPair">
      <label>Examination year
        <select disabled={!years.length} value={year ?? ""} onChange={e => update({ ...draft, year: Number(e.target.value) || undefined })}>
          <option value="">Choose year</option>
          {years.map(year => <option key={year}>{year}</option>)}
        </select>
      </label>
      <label>Qualification or pathway
        <select value={draft.stage} onChange={e => update({ ...draft, stage: e.target.value as SetupStage })}>
          {Object.entries(stageLabels).map(([stage, label]) => <option key={stage} value={stage}>{label}</option>)}
        </select>
      </label>
    </div>
    <div className="setupComponents">
      {routes.length > 1 ? <label>Paper combination
        <select value={papers?.join(",") ?? ""} onChange={e => update({
          ...draft, papers: { ...draft.papers, [draft.stage]: e.target.value },
        })}>
          <option value="">Choose a combination</option>
          {routes.map(route => <option key={route.join(",")} value={route.join(",")}>{paperLabel(route)}</option>)}
        </select>
      </label> : <b>Paper combination</b>}
      {!edition && <p>{years.length ? "Choose an examination year to see the papers for that syllabus." :
        `No bundled syllabus is available for ${minimumYear} or later. Go back to change your subjects.`}</p>}
      {papers && <ul className="setupPaperList">
        {papers.map(paper => <li key={paper}>
          {paper === 3 && subject.optionalPractical ? <label className="setupPractical">
            <input type="checkbox" checked={!!draft.includePractical}
              onChange={e => update({ ...draft, includePractical: e.target.checked })} />
            Paper 3 · {subject.paperTitles[paper]} <span className="setupOptional">(optional)</span>
          </label> : <><Check size={14} aria-hidden="true" /> Paper {paper} · {subject.paperTitles[paper]}</>}
        </li>)}
      </ul>}
      {subject.optionalPractical && papers?.includes(3) && <p>
        Paper 3 is optional for practice tracking. You can enable it later in Settings.
      </p>}
      {carried && <p>For this staged route, carry forward the AS result from {paperLabel(carried)}. Check Cambridge’s carry-forward rules with your exam centre.</p>}
      {draft.stage === "AS" && papers?.includes(2) && subject.paperTitles[2] === "Pure Mathematics 2" &&
        <p>This pure mathematics route is available for AS Level only.</p>}
    </div>
    <label>Examination series <span className="setupOptional">(optional)</span>
      <select value={draft.series ?? ""} onChange={e => update({ ...draft, series: e.target.value || undefined })}>
        <option value="">No series selected</option>
        {subject.series.map(series => <option key={series} value={series}>{seriesLabel(series)}</option>)}
      </select>
    </label>
  </fieldset>;
}

export function Onboarding({ service, epoch, close }: {
  service: OnboardingService;
  epoch: string;
  close: (completed: boolean) => void;
}) {
  const [catalogue, setCatalogue] = useState<SetupCatalogue>();
  const [loadError, setLoadError] = useState("");
  const [retry, setRetry] = useState(0);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [drafts, setDrafts] = useState<Record<string, SubjectDraft>>({});
  const [phase, setPhase] = useState(0);
  const [minimumYear, setMinimumYear] = useState(() => new Date().getFullYear());
  const [active, setActive] = useState("");
  const [busy, setBusy] = useState<"finish" | "skip">();
  const submitting = useRef(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const scroll = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const node = dialog.current;
    node?.showModal();
    return () => node?.close();
  }, []);
  useEffect(() => {
    heading.current?.focus();
    scroll.current?.scrollTo(0, 0);
  }, [phase, active]);
  useEffect(() => {
    const refresh = () => setMinimumYear(new Date().getFullYear());
    const timer = window.setInterval(refresh, 30_000);
    window.addEventListener("focus", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, []);
  useEffect(() => {
    let current = true;
    service.options().then(({ subjects }) => {
      if (current) setCatalogue(subjects);
    }).catch((err: Error) => {
      if (current) setLoadError(err.message);
    });
    return () => { current = false; };
  }, [service, retry]);

  const codes = Object.keys(catalogue ?? {}).sort((left, right) =>
    (visualOrder.indexOf(left) + 1 || visualOrder.length + 1) -
    (visualOrder.indexOf(right) + 1 || visualOrder.length + 1)
  );
  const chosen = codes.filter(code => selected.includes(code));
  const configured = chosen.flatMap(code => {
    const selection = setupSelection(code, catalogue![code], minimumYear, drafts[code]);
    return selection ? [selection] : [];
  });
  const current = catalogue?.[active];
  const selectedIndex = chosen.indexOf(active);
  const nextSubject = chosen[selectedIndex + 1];
  const ready = configured.some(subject => subject.code === active);

  function visit(nextPhase: number, code = active) {
    setError("");
    setActive(code);
    setPhase(nextPhase);
  }

  function review() {
    const incomplete = chosen.find(code => !configured.some(subject => subject.code === code));
    if (incomplete) {
      visit(2, incomplete);
      setError("Complete the examination details for this subject before reviewing setup.");
    } else visit(3);
  }

  function dismiss(completed = false) {
    dialog.current?.close();
    close(completed);
  }

  async function submit(action: "finish" | "skip") {
    if (submitting.current || (action === "finish" && configured.length !== chosen.length)) return;
    if (action === "finish" && new Date().getFullYear() !== minimumYear) {
      setMinimumYear(new Date().getFullYear());
      setError("The calendar year changed. Review your examination years before finishing.");
      return;
    }
    submitting.current = true;
    setBusy(action);
    setError("");
    try {
      if (action === "skip") await service.skip(epoch);
      else await service.finish(epoch, configured);
      dismiss(action === "finish");
    } catch (err) {
      const detail = err instanceof Error ? err.message : "Could not save setup.";
      setError(`${detail} Try again, or reload if another tab changed the workspace.`);
    } finally {
      submitting.current = false;
      setBusy(undefined);
    }
  }

  const title = phase === 0 ? "Make it yours" : phase === 1 ? "Choose your subjects" : phase === 2 ? current?.name : "Review your setup";
  return <dialog className="setupDialog" ref={dialog} aria-labelledby="setup-title" onCancel={event => {
    event.preventDefault();
    if (!submitting.current) dismiss();
  }}>
    <div className="setupLayout">
      <div className="setupMain">
        <div className="setupHeading">
          <span className="setupStep">Step {phase + 1} of {phases.length}</span>
          <h2 ref={heading} id="setup-title" tabIndex={-1}>{title}</h2>
          <p>{phase === 0 ? "Welcome to CIE Tracker. Choose how your workspace looks."
            : phase === 1 ? "Select the Cambridge subjects you’re studying."
            : phase === 2 ? `${active} · Cambridge International`
            : "Confirm your exam details before setting up your workspace."}</p>
        </div>
        <div className="setupScroll" ref={scroll}>
          {phase === 0 && <div>
            <AppearanceChoices disabled={!!busy} />
            <p className="appearanceNote">You can change this later in Settings → Appearance.</p>
          </div>}
          {phase === 1 && <>
            {!catalogue && !loadError && <p role="status">Loading the bundled subject catalogue…</p>}
            {loadError && <div className="setupFailure">
              <p role="alert">{loadError}</p>
              <button disabled={!!busy} onClick={() => { setLoadError(""); setRetry(retry + 1); }}>Retry loading subjects</button>
            </div>}
            {catalogue && <div className="setupGrid">
              {codes.map(code => {
                const checked = selected.includes(code);
                const unavailable = !eligibleYears(catalogue[code], minimumYear).length;
                return <button className="setupCard" key={code} type="button" aria-pressed={checked}
                  disabled={!!busy || (unavailable && !checked)} onClick={() => setSelected(previous => checked
                    ? previous.filter(value => value !== code) : [...previous, code])}>
                  <SubjectIcon code={code} />
                  <span><b>{catalogue[code].name}</b><small>{code}{unavailable && ` · No bundled years from ${minimumYear}`}</small></span>
                  <span className="setupTick">{checked ? <Check size={14} aria-hidden="true" /> : <Circle size={14} aria-hidden="true" />}</span>
                </button>;
              })}
            </div>}
          </>}
          {phase === 2 && current && <ConfigureSubject subject={current} draft={drafts[active] ?? initialDraft}
            busy={!!busy} minimumYear={minimumYear} update={draft => {
              setError("");
              setDrafts(previous => ({ ...previous, [active]: draft }));
            }} />}
          {phase === 3 && <div className="setupReview">
            {configured.length !== chosen.length && <p role="alert">
              Some examination years are no longer available. Go back and update your choices.
            </p>}
            <ul className="setupReviewList">
              {configured.map(selection => {
                const subject = catalogue![selection.code];
                const edition = subject.years[selection.year];
                return <li key={selection.code}>
                  <div className="setupReviewSubject">
                    <SubjectIcon code={selection.code} />
                    <div><b>{subject.name}</b><small>{selection.code} · {selection.year}</small></div>
                  </div>
                  <div>{stageLabels[selection.stage]}<small>Tracking {paperLabel(selection.papers)}</small></div>
                  <div>Syllabus {edition.sourceYears.length > 1
                    ? `${edition.sourceYears.at(0)}–${edition.sourceYears.at(-1)}` : edition.sourceYears[0]}
                    <small>Version {edition.revision}{selection.series && ` · ${seriesLabel(selection.series)}`}</small>
                  </div>
                </li>;
              })}
            </ul>
            <div className="setupIncludes">
              <b>Workspace setup includes</b>
              <p><Check size={15} aria-hidden="true" /> Selected subjects and paper types</p>
              <p><Check size={15} aria-hidden="true" /> Bundled syllabus topics and subtopics for those papers</p>
              {configured.some(row => catalogue![row.code].variantReferenceYear) &&
                <p><Check size={15} aria-hidden="true" /> Variants documented in bundled historical tables</p>}
              <small>Use the exact variant printed on each past paper when you add it.</small>
            </div>
          </div>}
        </div>
        <div className="setupFooter">
          {error && <p className="setupFailure" role="alert">{error}</p>}
          {busy && <p role="status">{busy === "finish" ? "Setting up your workspace…" : "Saving your preference…"}</p>}
          <div className="setupActions">
            {phase > 0 && <button className="setupBack" disabled={!!busy} onClick={() => {
              if (phase === 3) visit(2, chosen.at(-1));
              else if (phase === 2 && selectedIndex > 0) visit(2, chosen[selectedIndex - 1]);
              else visit(phase - 1);
            }}><ArrowLeft /> Back</button>}
            {phase < 2 && <button disabled={!!busy} onClick={() => void submit("skip")}>Skip setup</button>}
            {phase === 1 && <span className="setupCount" aria-live="polite">
              {chosen.length} {chosen.length === 1 ? "subject" : "subjects"} selected
            </span>}
            {phase < 2 ? (
              <button className="primary" disabled={!!busy || (phase === 1 && !chosen.length)}
                onClick={() => phase === 0 ? visit(1) : visit(2, chosen.includes(active) ? active : chosen[0])}>
                Continue <ArrowRight />
              </button>
            ) : phase === 2 ? (
              <button className="primary" disabled={!ready} onClick={() => nextSubject ? visit(2, nextSubject) : review()}>
                {nextSubject ? "Next subject" : "Review setup"} <ArrowRight />
              </button>
            ) : (
                <button className="primary" disabled={!!busy || configured.length !== chosen.length} onClick={() => void submit("finish")}>
                  {busy === "finish" ? "Finishing…" : "Finish setup"} <Check />
                </button>
            )}
          </div>
        </div>
      </div>
      <div className="setupRail" aria-label="Setup progress">
        <ol className="setupPhases">
          {phases.map(([name, description], index) => <li key={name} className={index < phase ? "done" : ""} aria-current={index === phase ? "step" : undefined}>
            <span className="setupPhaseMarker" aria-hidden="true">{index < phase ? <Check size={15} /> : index + 1}</span>
            <div className="setupPhaseDetail">
              <b>{name}</b><small>{description}</small>
              {index !== phase && <span className="sr-only">{index < phase ? "Completed" : "Pending"}</span>}
              {index === 2 && phase === 2 && <>
                <ul className="setupSubjectProgress">
                  {chosen.map(code => {
                    const complete = configured.some(subject => subject.code === code);
                    const state = active === code ? "Current" : complete ? "Completed" : "Pending";
                    return <li key={code}>
                      <button disabled={!!busy} onClick={() => visit(2, code)} aria-current={active === code ? "true" : undefined}
                        aria-label={`${catalogue![code].name} · ${state}`}>
                        {complete ? <Check size={13} /> : <Circle size={13} />}
                        <span>{catalogue![code].name}</span><small>{code}</small>
                      </button>
                    </li>;
                  })}
                </ul>
                <small aria-live="polite">{configured.length} of {chosen.length} configured</small>
              </>}
            </div>
          </li>)}
        </ol>
      </div>
    </div>
  </dialog>;
}

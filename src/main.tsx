/// <reference types="vite/client" />
import { ServiceContext } from "./Services";
import { createHttpServices } from "./http";
import { observeWorkspace } from "./repository";
import { ThresholdProvider } from "./ThresholdLookup";
import { useContext, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  LayoutDashboard,
  Files,
  PencilLine,
  Layers3,
  ChartNoAxesColumnIncreasing,
  NotebookPen,
  Settings as Cog,
  Menu,
  ChevronRight,
  CalendarDays,
  HardDrive,
  X,
  PanelLeft,
} from "lucide-react";
import {
  type DB,
  type Save,
  type Remove,
  type Attempt,
} from "./data";
import { Sky, Cat } from "./Art";
import { Overview } from "./Overview";
import { Settings } from "./Catalog";
import { Papers } from "./Papers";
import { MarkPage } from "./Mark";
import { ErrorLog } from "./ErrorLog";
import { Empty } from "./ui";
import { Onboarding } from "./Onboarding";
import "./style.css";

const android = import.meta.env.MODE === "android";
const setDrawerOpen = android
  ? import("@capacitor/core").then(({ registerPlugin }) => {
      const drawer = registerPlugin<{
        setOpen(options: { open: boolean; editing: boolean }): Promise<void>;
      }>("NavigationDrawer");
      return (open: boolean, editing: boolean) => drawer.setOpen({ open, editing });
    })
  : null;
const pages = [
  ["Dashboard", LayoutDashboard],
  ["Papers", Files],
  ["Mark paper", PencilLine],
  ["Topics", Layers3],
  ["Analytics", ChartNoAxesColumnIncreasing],
  ...(!android ? [["Error Log", NotebookPen]] as const : []),
  ["Settings", Cog],
] as const;
const nav = pages;
const descriptions: Record<string, string> = {
  Dashboard: "Completed full papers, including retakes.",
  Papers: android ? "Your past papers and attempts." : "Your past papers, attempts and supporting documents.",
  "Mark paper": "Record marks and reflect on your practice.",
  Topics: "Review tagged questions and find your revision priorities.",
  Analytics: "Explore your results across papers and retakes.",
  "Error Log": "Review marks lost and question notes by syllabus topic.",
  Settings: "Manage your syllabus, grading and local workspace.",
};
function linkedAttempt() {
  return android ? "" : /^#mark-paper\/([\da-f-]+)$/i.exec(location.hash)?.[1] ?? "";
}
function route() {
  if (linkedAttempt()) return "Mark paper";
  return nav.find(([name]) => name.toLowerCase().replace(" ", "-") === location.hash.slice(1))?.[0]
    ?? "Dashboard";
}
function App() {
  const services = useContext(ServiceContext)!;
  const [readError, setReadError] = useState("");
  const [d, D] = useState<DB | null>(null),
    [page, P] = useState<string>(route),
    [editing, A] = useState<Attempt | null>(null),
    [attemptLink, setAttemptLink] = useState(linkedAttempt),
    [open, O] = useState(false),
    [error, E] = useState(""),
    [loading, L] = useState(false);
  const [setupIntent, setSetupIntent] = useState<{ epoch: string; open: boolean }>();
  const setup = android ? undefined : d?._onboarding;
  const canSetup = setup && services.onboarding && !d?.subjects.length &&
    (setup.status === "skipped" || setup.status === "fresh");
  const setupOpen = canSetup && (setupIntent?.epoch === setup.epoch
    ? setupIntent.open
    : setup.status === "fresh");
  const reopenSetup = canSetup ? () => setSetupIntent({ epoch: setup.epoch, open: true }) : undefined;
  const selected = editing ?? d?.attempts.find(attempt => attempt.id === attemptLink) ?? null;
  const blocker = useRef<(() => Promise<boolean>) | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    void setDrawerOpen?.then((setOpen) => setOpen(open, !!selected));
    if (!open) return;
    const mobile = window.matchMedia("(max-width: 760px)");
    const close = () => O(false);
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") close();
    }
    mobile.addEventListener("change", close);
    window.addEventListener("drawerBack", close);
    window.addEventListener("keydown", escape);
    return () => {
      mobile.removeEventListener("change", close);
      window.removeEventListener("drawerBack", close);
      window.removeEventListener("keydown", escape);
    };
  }, [open, selected]);
  useEffect(() => {
    L(true);
    const workspace = observeWorkspace(services.tracker, D, (error) => {
      setReadError(error?.message || "");
      L(false);
    });
    return workspace.dispose;
  }, [services, retry]);
  useEffect(() => {
    async function moved() {
      if (blocker.current && !(await blocker.current())) {
        history.replaceState(null, "", attemptLink ? `#mark-paper/${attemptLink}` : "#mark-paper");
        return;
      }
      A(null);
      setAttemptLink(linkedAttempt());
      P(route());
      O(false);
    }
    function markBack() {
      if (selected && !open) history.back();
    }
    window.addEventListener("markBack", markBack);
    window.addEventListener("popstate", moved);
    return () => {
      window.removeEventListener("markBack", markBack);
      window.removeEventListener("popstate", moved);
    };
  }, [selected, open, attemptLink]);
  function move(s: string) {
    history.pushState(null, "", "#" + s.toLowerCase().replace(" ", "-"));
    P(s);
    setAttemptLink("");
    O(false);
    window.scrollTo(0, 0);
  }
  async function go(s: string) {
    if (blocker.current && !(await blocker.current())) return;
    A(null);
    move(s);
  }
  function edit(a: Attempt) {
    A(a);
    move("Mark paper");
  }
  const save: Save = async (k, r, previous) => {
    try {
      const base = previous === undefined
        ? d?.[k].find((x) => x.id === r.id) || null
        : previous;
      await services.tracker.saveRecord(k, r, base);
      E("");
    } catch (e) {
      // Android draft errors already appear in the editor's status area.
      if (!(services.local && k === "attempts" && (r as Attempt).status === "Draft"))
        E((e as Error).message);
      throw e;
    }
  };
  const remove: Remove = async (k, r) => {
    if (
      !confirm(
        "Permanently delete this record? Linked records must be removed first.",
      )
    )
      return;
    try {
      if (k === "papers") throw Error("Review paper deletion first");
      if (k === "attachments") await services.attachments.remove(r.id);
      else await services.tracker.deleteRecord(k, r.id);
    } catch (e) {
      E((e as Error).message);
      alert((e as Error).message);
      throw e;
    }
  };
  const content = (
    <div className="app">
      {open && (
        <button
          className="scrim"
          aria-label="Close navigation"
          onClick={() => O(false)}
        />
      )}
      <aside id="workspace-drawer" className={open ? "open" : ""}>
        <div className="brand">
          CIE Tracker
          <small>{android ? "DEV · Offline tracker" : "Past paper journal"}</small>
        </div>
        <nav aria-label="Workspace">
          {nav.map(([n, I]) => (
            <button
              key={n}
              className={
                (page === n ? "active " : "") +
                (n === "Settings" ? "settingsNav" : "")
              }
              aria-current={page === n ? "page" : undefined}
              onClick={() => void go(n)}
            >
              <I size={19} />
              {n}
            </button>
          ))}
        </nav>
        <div className="sideBottom">
          <Cat />
          <div className="local">
            <i />
            {d?._workspace
              ? <div className="localIdentity" title={`${d._workspace.name} — ${d._workspace.directory}`}>
                  <strong>{d._workspace.name}</strong><small>Local workspace</small>
                </div>
              : "Local workspace"}
            <HardDrive size={14} aria-hidden="true" />
          </div>
        </div>
      </aside>
      <main inert={open}>
        <header>
          <div className="crumb">
            <button
              className="mobile icon"
              aria-label="Open menu"
              aria-controls="workspace-drawer"
              aria-expanded={open}
              onClick={() => O(true)}
            >
              <Menu />
            </button>
            <PanelLeft size={16} className="desktop" />
            {android ? (
              <strong className="devBadge">DEV</strong>
            ) : (
              <span>Workspace</span>
            )}
            <ChevronRight size={13} />
            <b>{page}</b>
          </div>
          <span className="date">
            <CalendarDays size={14} />
            {new Date().toLocaleDateString(undefined, {
              weekday: "short",
              month: "short",
              day: "numeric",
            })}
          </span>
        </header>
        <div className="content">
          <div className={page === "Dashboard" ? "hero" : "pageHeading"}>
            {page === "Dashboard" && <Sky />}
            <div className={page === "Dashboard" ? "heroText" : undefined}>
              <h1>{page}</h1>
              <p>{descriptions[page]}</p>
            </div>
          </div>
          {readError && (
            <div role="alert" className="error">
              {readError}
              {d && (
                <button disabled={loading} onClick={() => setRetry(retry + 1)}>
                  Retry loading workspace
                </button>
              )}
            </div>
          )}
          {error && (
            <div role="alert" className="error">
              {error}
              <button onClick={() => E("")} aria-label="Dismiss error">
                <X size={14} />
              </button>
            </div>
          )}
          {!d ? (
            <section className="panel">
              {loading ? (
                "Opening local workspace…"
              ) : (
                <button onClick={() => setRetry(retry + 1)}>
                  Retry loading workspace
                </button>
              )}
            </section>
          ) : !android && !d.subjects.length && page !== "Settings" && !attemptLink ? (
            <section className="panel">
              <Empty title="No subjects enabled">
                {canSetup ? "Choose the subjects and syllabuses you study to get started." :
                  "Add a subject in Settings → Subjects to start tracking your papers."}
              </Empty>
              {reopenSetup
                ? <button onClick={reopenSetup}>Start subject setup</button>
                : <button onClick={() => void go("Settings")}>Open Settings</button>}
            </section>
          ) : (
            <>
              {["Dashboard", "Analytics", "Topics"].includes(page) && (
                <Overview
                  key={page}
                  d={d}
                  page={page}
                  go={go}
                  edit={edit}
                  save={save}
                />
              )}{" "}
              {page === "Papers" && (
                <Papers {...{ d, save, remove, edit }} />
              )}
              {page === "Mark paper" && (
                attemptLink && !selected ? (
                  <section className="panel">
                    <p>This attempt is no longer available.</p>
                    <button onClick={() => void go("Error Log")}>Back to Error Log</button>
                  </section>
                ) : (
                  <MarkPage
                    {...{ d, selected, edit, save }}
                    guard={(fn) => {
                      blocker.current = fn;
                    }}
                    finish={() => {
                      A(null);
                      move("Papers");
                    }}
                  />
                )
              )}
              {!android && page === "Error Log" && <ErrorLog d={d} />}
              {page === "Settings" && (
                <Settings key={d._workspace?.epoch} {...{ d, save, remove, reopenSetup }} />
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
  return <ThresholdProvider>
    {content}
    {setupOpen && services.onboarding && <Onboarding
      key={setup.epoch} epoch={setup.epoch} service={services.onboarding}
      close={completed => {
        setSetupIntent({ epoch: setup.epoch, open: false });
        if (completed) {
          A(null);
          move("Dashboard");
        }
      }}
    />}
  </ThresholdProvider>;
}
const root = createRoot(document.getElementById("root")!);
async function start() {
  if (!android) return createHttpServices();
  const {registerPlugin,Capacitor} = await import("@capacitor/core");
  const {createAndroidServices} = await import("./android");
  return createAndroidServices(registerPlugin("Tracker"), () => {
    root.unmount();
    location.reload();
  }, Capacitor.isPluginAvailable("Pairing") ? registerPlugin("Pairing") : undefined);
}
void start().then(services => root.render(
  <ServiceContext.Provider value={services}><App /></ServiceContext.Provider>
)).catch(() => root.render(<button onClick={() => location.reload()}>Retry opening workspace</button>));

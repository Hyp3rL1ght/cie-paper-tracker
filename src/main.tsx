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
import "./style.css";
// Phase 3 packages a read-only preview. Never request a laptop workspace.
const prototype = import.meta.env.MODE === "android";
const setDrawerOpen = prototype
  ? import("@capacitor/core").then(({ registerPlugin }) => {
      const drawer = registerPlugin<{
        setOpen(options: { open: boolean }): Promise<void>;
      }>("NavigationDrawer");
      return (open: boolean) => drawer.setOpen({ open });
    })
  : null;
const pages = [
  ["Dashboard", LayoutDashboard],
  ["Papers", Files],
  ["Mark paper", PencilLine],
  ["Topics", Layers3],
  ["Analytics", ChartNoAxesColumnIncreasing],
  ["Settings", Cog],
] as const;
const nav = prototype
  ? pages.filter(([name]) => ["Dashboard", "Topics", "Analytics"].includes(name))
  : pages;
const descriptions: Record<string, string> = {
  Dashboard: "Completed full papers, including retakes.",
  Papers: "Your past papers, attempts and supporting documents.",
  "Mark paper": "Record marks and reflect on your practice.",
  Topics: "Review tagged questions and find your revision priorities.",
  Analytics: "Explore your results across papers and retakes.",
  Settings: "Manage your syllabus, grading and local workspace.",
};
function route() {
  return (
    nav.find(
      ([n]) => n.toLowerCase().replace(" ", "-") === location.hash.slice(1),
    )?.[0] || "Dashboard"
  );
}
function App() {
  const services = useContext(ServiceContext);
  const [readError, setReadError] = useState("");
  const [probe, setProbe] = useState("");
  const [d, D] = useState<DB | null>(null),
    [page, P] = useState<string>(route),
    [selected, A] = useState<Attempt | null>(null),
    [open, O] = useState(false),
    [error, E] = useState(""),
    [loading, L] = useState(false);
  const blocker = useRef<(() => Promise<boolean>) | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    void setDrawerOpen?.then((setOpen) => setOpen(open));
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
  }, [open]);
  useEffect(() => {
    L(true);
    if (services) {
      const workspace = observeWorkspace(services.tracker, D, (error) => {
        setReadError(error?.message || "");
        L(false);
      });
      return workspace.dispose;
    }
    async function checkStorage() {
      try {
        const { registerPlugin } = await import("@capacitor/core");
        const storage = registerPlugin<{
          check(): Promise<{ version: string; count: number; marker: string }>;
        }>("StorageProbe");
        const { version, count, marker } = await storage.check();
        setProbe(
          `SQLite ${version} passed · Check ${count} · Store ${marker.slice(0, 8)}`,
        );
        D({
          subjects: [],
          components: [],
          topics: [],
          exams: [],
          papers: [],
          attempts: [],
          thresholds: [],
          attachments: [],
        });
        setReadError("");
      } catch (error) {
        setReadError((error as Error).message);
      } finally {
        L(false);
      }
    }
    void checkStorage();
  }, [services, retry]);
  useEffect(() => {
    async function moved() {
      if (blocker.current && !(await blocker.current())) {
        history.replaceState(null, "", "#mark-paper");
        return;
      }
      A(null);
      P(route());
      O(false);
    }
    window.addEventListener("popstate", moved);
    return () => window.removeEventListener("popstate", moved);
  }, []);
  function move(s: string) {
    history.pushState(null, "", "#" + s.toLowerCase().replace(" ", "-"));
    P(s);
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
      if (!services) throw Error("This workspace is read-only");
      const base = previous === undefined
        ? d?.[k].find((x) => x.id === r.id) || null
        : previous;
      await services.tracker.saveRecord(k, r, base);
      E("");
    } catch (e) {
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
      if (!services) throw Error("This workspace is read-only");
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
          <small>{prototype ? "DEV · Offline preview" : "Past paper journal"}</small>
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
            Local workspace <HardDrive size={14} />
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
            {prototype ? (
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
          {prototype && (
            <section className="panel" role="status">
              <h2>Offline storage check</h2>
              <p>{probe || (readError ? "Native check failed" : "Checking native SQLite…")}</p>
              <p>Read-only preview. No study records, laptop connection or sync.</p>
            </section>
          )}
          {!d ? (
            <section className="panel">
              {loading ? (
                "Opening local workspace…"
              ) : (
                <button onClick={() => setRetry(retry + 1)}>
                  {prototype ? "Retry storage check" : "Retry loading workspace"}
                </button>
              )}
            </section>
          ) : (
            <>
              {["Dashboard", "Analytics", "Topics"].includes(page) && (
                <Overview
                  key={page}
                  d={d}
                  page={page}
                  go={prototype ? undefined : go}
                  edit={edit}
                  save={save}
                />
              )}{" "}
              {page === "Papers" && (
                <Papers {...{ d, save, remove, edit }} />
              )}
              {page === "Mark paper" && (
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
              )}
              {page === "Settings" && (
                <Settings {...{ d, save, remove }} />
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
  return services ? <ThresholdProvider>{content}</ThresholdProvider> : content;
}
createRoot(document.getElementById("root")!).render(
  <ServiceContext.Provider value={prototype ? null : createHttpServices()}>
    <App />
  </ServiceContext.Provider>,
);

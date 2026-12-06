import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Download } from "lucide-react";
import { api, type Threshold } from "./data";

const preference = "cie-automatic-thresholds";
type Lookup = {
  status:
    | "loading"
    | "fetched"
    | "cached"
    | "existing"
    | "review"
    | "network"
    | "unavailable"
    | "changed";
  message?: string;
  source?: string;
  threshold?: Threshold;
};
const Context = createContext<{
  enabled: boolean;
  setEnabled: (enabled: boolean) => void;
  statuses: Record<string, Lookup>;
  lookup: (paper: string, manual: boolean) => Promise<void>;
} | null>(null);

export function ThresholdProvider({
  children,
  onThreshold,
}: {
  children: ReactNode;
  onThreshold: (threshold: Threshold) => void;
}) {
  const [enabled, setEnabled] = useState(
    () => localStorage.getItem(preference) === "true",
  );
  const [statuses, setStatuses] = useState<Record<string, Lookup>>({});
  const pending = useRef(new Set<string>());
  const attempted = useRef(new Set<string>());

  const lookup = useCallback(
    async (paper: string, manual: boolean) => {
      if (
        pending.current.has(paper) ||
        (!manual && attempted.current.has(paper))
      )
        return;
      pending.current.add(paper);
      attempted.current.add(paper);
      const update = (status: Lookup) =>
        setStatuses((previous) => ({ ...previous, [paper]: status }));
      update({ status: "loading" });
      try {
        const outcome: Lookup = await api(
          "papers/" + paper + "/thresholds/fetch",
          { method: "POST" },
        );
        if (outcome.threshold) onThreshold(outcome.threshold);
        update(outcome);
      } catch (error) {
        update({ status: "network", message: (error as Error).message });
      } finally {
        pending.current.delete(paper);
      }
    },
    [onThreshold],
  );

  return (
    <Context.Provider
      value={{
        enabled,
        setEnabled(value) {
          localStorage.setItem(preference, String(value));
          setEnabled(value);
        },
        statuses,
        lookup,
      }}
    >
      {children}
    </Context.Provider>
  );
}

export function AutomaticThresholdSetting() {
  const { enabled, setEnabled } = useContext(Context)!;
  return (
    <div className="thresholdStatus">
      <label>
        <input
          type="checkbox"
          checked={enabled}
          onChange={(event) => setEnabled(event.target.checked)}
        />{" "}
        Automatically look up missing thresholds while marking
      </label>
      <p className="sub">
        Cambridge receives requests for the syllabus and exam series. Marks and
        notes stay on this device.
      </p>
    </div>
  );
}

export function ThresholdLookup({
  paper,
  threshold,
  automatic = false,
  markedMaximum,
  review,
}: {
  paper: string;
  threshold?: Threshold;
  automatic?: boolean;
  markedMaximum?: number | null;
  review?: (source?: string) => void;
}) {
  const { enabled, statuses, lookup } = useContext(Context)!;
  const lookupStatus = statuses[paper];
  const status = lookupStatus?.status;
  const busy = status === "loading";
  useEffect(() => {
    if (automatic && enabled && !threshold) void lookup(paper, false);
  }, [automatic, enabled, lookup, paper, threshold]);

  const source = lookupStatus?.source || threshold?.source;
  let officialSource: string | undefined;
  if (source?.startsWith("https://www.cambridgeinternational.org/"))
    officialSource = source;
  const maximumMismatch =
    threshold?.maximum != null &&
    markedMaximum != null &&
    threshold.maximum !== markedMaximum;
  let message = "No verified boundaries saved.";
  if (busy) message = "Checking Cambridge’s published tables…";
  else if (threshold?.verified) {
    message =
      status === "fetched"
        ? "Verified Cambridge boundaries saved."
        : "Verified component boundaries available offline.";
    if (maximumMismatch)
      message +=
        " Grade is N/A because the marks entered use a different maximum.";
    if (threshold.maximum != null)
      message += " Official raw maximum " + threshold.maximum + ".";
  } else if (threshold)
    message =
      "A saved threshold set needs verification. Review it in Grade thresholds.";
  else if (lookupStatus?.message) message = lookupStatus.message;
  return (
    <div className="thresholdStatus">
      <p className="sub" role="status">
        {message}
      </p>
      <div className="actions">
        {!threshold && (
          <button
            type="button"
            disabled={busy}
            onClick={() => void lookup(paper, true)}
          >
            <Download />
            {busy ? "Fetching…" : "Fetch Cambridge thresholds"}
          </button>
        )}
        {officialSource && (
          <a href={officialSource} target="_blank" rel="noreferrer">
            Open Cambridge source
          </a>
        )}
        {review && !threshold && !busy && (
          <button
            type="button"
            onClick={() =>
              review(status === "review" ? officialSource : undefined)
            }
          >
            {status === "review"
              ? "Review and enter boundaries"
              : "Enter boundaries manually"}
          </button>
        )}
      </div>
    </div>
  );
}

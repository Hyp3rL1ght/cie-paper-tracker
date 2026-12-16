import { useEffect, useState } from "react";
import type { ImportFormat, LocalFiles } from "./repository";
import { Field } from "./ui";

export function LocalTransfer({ files }: { files: LocalFiles }) {
  const [format, setFormat] = useState<ImportFormat | "recovery">("csv");
  const [review, setReview] = useState<{ summary: string; token: string }>();
  const [points, setPoints] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    void files.points().then(setPoints, (e) => setMessage(e.message));
    return () => {
      void files.cancel().catch(() => {});
    };
  }, [files]);
  async function run(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setReview(undefined);
    setMessage("");
    try {
      await action();
    } catch (error) {
      setMessage((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const restore = format === "json" || format === "recovery";
  return (
    <fieldset disabled={busy} className="form">
      <p className="sub">
        Portable study JSON works with desktop and excludes PDFs and history.
        Full Android recovery includes deleted history and pending operations.
        Keep these files private.
      </p>
      <div className="actions">
        {(["csv", "json", "recovery"] as const).map((key, i) => (
          <button
            key={key}
            onClick={() =>
              void run(async () => {
                await files.export(key);
                setMessage("Export complete.");
              })}
          >
            {[
              "Export CSV",
              "Portable study JSON",
              "Full Android recovery JSON",
            ][i]}
          </button>
        ))}
      </div>
      <Field label="Import format">
        <select
          value={format}
          onChange={(e) => {
            setFormat(e.target.value as typeof format);
            void files.cancel().catch(() => {});
            setReview(undefined);
            setMessage("");
          }}
        >
          <option value="csv">Record CSV · merge</option>
          <option value="thresholds">Threshold CSV · exact paper match</option>
          <option value="json">Portable study JSON · replace workspace</option>
          <option value="recovery">
            Full Android recovery · replace workspace
          </option>
        </select>
      </Field>
      {format === "thresholds" && (
        <code style={{ overflowWrap: "anywhere" }}>
          syllabus,year,session,component,variant,source,provenance,verified,A,B,C,D,E
        </code>
      )}
      {format === "json" && (
        <p className="sub">
          Creates a fresh history with pending records. Backups containing PDFs
          cannot be restored here.
        </p>
      )}
      <button
        onClick={() =>
          void run(async () => setReview(await files.preview(format)))}
      >
        Choose local file and preview
      </button>
      {points.length > 0 && (
        <details>
          <summary>Automatic pre-restore recovery</summary>
          {points.map((name) => (
            <button
              key={name}
              onClick={() =>
                void run(async () => {
                  setFormat("recovery");
                  setReview(await files.preview("recovery", name));
                })}
            >
              Review {new Date(Number(name.split("-")[2])).toLocaleString()}
            </button>
          ))}
        </details>
      )}
      {review && (
        <>
          <p>{review.summary}</p>
          <div className="actions">
            <button onClick={() => void run(() => files.cancel())}>
              Cancel
            </button>
            <button
              className={restore ? "danger" : "primary"}
              onClick={() => {
                if (confirm(review.summary + " Continue?")) {
                  void run(async () => {
                    await files.apply(review.token);
                    setMessage("Import complete.");
                  });
                }
              }}
            >
              Confirm {restore ? "restore" : "import"}
            </button>
          </div>
        </>
      )}
      <output style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
        {busy ? "Working…" : message}
      </output>
    </fieldset>
  );
}

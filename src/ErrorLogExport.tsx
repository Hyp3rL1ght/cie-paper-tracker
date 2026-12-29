import { useEffect, useMemo, useState } from "react";
import { Download } from "lucide-react";
import { useServices } from "./Services";
import type { DB } from "./data";
import type { compileErrorLog } from "./errorLogCore";
import { errorLogMarkdown, exportScopes, prepareErrorLogReport, type ExportScope } from "./errorLogReport";
import { Field, Modal, Select } from "./ui";

export function ErrorLogExport({ d, visible, subject, filters, close }: {
  d: DB;
  visible: ReturnType<typeof compileErrorLog>;
  subject: string;
  filters: string[];
  close: () => void;
}) {
  const { syllabus } = useServices();
  const [format, setFormat] = useState<"pdf" | "md">("pdf");
  const [scope, setScope] = useState<ExportScope>("filtered");
  const [summary, setSummary] = useState(true);
  const [notesOnly, setNotesOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [download, setDownload] = useState("");
  const [error, setError] = useState("");
  const [metadata, setMetadata] = useState<Awaited<ReturnType<NonNullable<typeof syllabus>["options"]>>>();
  const [metadataError, setMetadataError] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!syllabus) return;
    let active = true;
    syllabus.options().then(result => {
      if (active) setMetadata(result);
    }).catch(() => {
      if (active) setMetadataError(true);
    });
    return () => { active = false; };
  }, [syllabus, retry]);

  const selected = d.subjects.find(item => item.id === subject);
  const report = useMemo(() => prepareErrorLogReport(d, visible, subject, filters, {
    scope, summary, notesOnly,
  }, metadata), [d, visible, subject, filters, scope, summary, notesOnly, metadata]);

  async function exportFile() {
    setError("");
    setDownload("");
    setBusy(true);
    try {
      const file = format === "md"
        ? new Blob([errorLogMarkdown(report)], { type: "text/markdown;charset=utf-8" })
        : await (await import("./errorLogPdf")).errorLogPdf(report);
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${report.filename}.${format}`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
      setDownload(`Download started for ${link.download}.`);
    } catch {
      setError(`Could not generate the ${format === "pdf" ? "PDF" : "Markdown"} file. Try again.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title="Export Error Log" close={close} busy={busy}>
      <fieldset className="form exportOptions" disabled={busy}>
        <div className="two">
          <Field label="File format">
            <Select label="File format" value={format} items={[["pdf", "PDF (.pdf)"], ["md", "Markdown (.md)"]]}
              onChange={value => setFormat(value === "md" ? "md" : "pdf")} />
          </Field>
          <Field label="Export scope">
            <select aria-label="Export scope" value={scope} onChange={event => {
              const value = event.target.value;
              setScope(value === "all" || value === "subject" ? value : "filtered");
            }}>
              {exportScopes.map(([value, label]) => (
                <option key={value} value={value} disabled={value === "subject" && !selected}>{label}</option>
              ))}
            </select>
          </Field>
        </div>
        <p className="sub">
          {scope === "filtered" ? "Uses the filters currently applied on this page."
            : scope === "subject" ? `Exports all entries for ${selected?.name ?? "the selected subject"} using the options below.`
            : "Exports all subjects using the options below."}
        </p>
        <label className="exportCheck">
          <input type="checkbox" checked={summary} onChange={event => setSummary(event.target.checked)} />
          Include summary statistics
        </label>
        <label className="exportCheck">
          <input type="checkbox" checked={notesOnly} onChange={event => setNotesOnly(event.target.checked)} />
          Only include questions with notes
        </label>
        <p role="status">{report.count} unique {report.count === 1 ? "entry" : "entries"} to export.</p>
        {!report.count && <p className="sub">Choose a broader scope or adjust the filters and export options.</p>}
        {syllabus && !metadata && !metadataError && <p role="status">Loading syllabus details…</p>}
        {metadataError && (
          <div role="alert" className="error">
            Could not load syllabus details.
            <button type="button" onClick={() => { setMetadataError(false); setRetry(retry + 1); }}>Retry</button>
          </div>
        )}
        {error && <p role="alert" className="error">{error}</p>}
        {download && <p role="status">{download}</p>}
        <div className="actions">
          <button type="button" className="primary" disabled={!report.count || (!!syllabus && !metadata)}
            onClick={() => void exportFile()}>
            <Download size={16} />
            {busy ? "Generating…" : "Download"}
          </button>
          <button type="button" onClick={close}>Close</button>
        </div>
      </fieldset>
    </Modal>
  );
}

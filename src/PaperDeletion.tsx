import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { api } from "./data";
import { Modal } from "./ui";

type Impact = {
  revision: string;
  completed: number;
  drafts: number;
  questions: number;
  mistakes: number;
  attachments: number;
  thresholds: number;
};

export function PaperDeletion({
  paper,
  title,
  close,
  deleted,
}: {
  paper: string;
  title: string;
  close: () => void;
  deleted: () => void;
}) {
  const [impact, setImpact] = useState<Impact>();
  const [error, setError] = useState("");
  const [attempt, retry] = useState(0);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let obsolete = false;
    void api("papers/" + paper + "/deletion").then(
      (value: Impact) => {
        if (!obsolete) setImpact(value);
      },
      (failure: Error) => {
        if (!obsolete) setError(failure.message);
      },
    );
    return () => {
      obsolete = true;
    };
  }, [paper, attempt]);

  async function remove() {
    if (!impact || busy) return;
    setBusy(true);
    try {
      await api(
        "papers/" +
          paper +
          "?" +
          new URLSearchParams({ revision: impact.revision }),
        { method: "DELETE" },
      );
    } catch (failure) {
      setError((failure as Error).message);
      setImpact(undefined);
      setBusy(false);
      return;
    }
    deleted();
  }

  return (
    <Modal title="Delete paper?" close={close} busy={busy}>
      <div className="form">
        <p>{title}</p>
        {error && <p role="alert">{error}</p>}
        {impact ? (
          <>
            <p className="sub">
              The paper and these records will be permanently deleted.
            </p>
            <dl className="deletionImpact">
              <dt>Completed attempts</dt>
              <dd>{impact.completed}</dd>
              <dt>Draft attempts</dt>
              <dd>{impact.drafts}</dd>
              <dt>Question rows</dt>
              <dd>{impact.questions}</dd>
              <dt>Mistake entries within question rows</dt>
              <dd>{impact.mistakes}</dd>
              <dt>PDF attachments</dt>
              <dd>{impact.attachments}</dd>
              <dt>Threshold sets</dt>
              <dd>{impact.thresholds}</dd>
            </dl>
          </>
        ) : (
          !error && (
            <p className="sub" role="status">
              Checking affected records…
            </p>
          )
        )}
        <div className="actions">
          <button autoFocus disabled={busy} onClick={close}>
            Cancel
          </button>
          {error && (
            <button
              onClick={() => {
                setError("");
                retry(attempt + 1);
              }}
            >
              Refresh counts
            </button>
          )}
          <button
            className="danger"
            disabled={!impact || busy}
            onClick={() => void remove()}
          >
            <Trash2 />
            {busy ? "Deleting…" : "Delete paper"}
          </button>
        </div>
      </div>
    </Modal>
  );
}

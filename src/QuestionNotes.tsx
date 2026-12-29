import { useState } from "react";
import { MathNote } from "./MathNote";
import { Field } from "./ui";

const examples = [
  ["Inline", "$x^2$"],
  ["Display", "$$\\frac{a}{b}$$"],
  ["Fractions", String.raw`\frac{1}{2}`],
  ["Powers and indices", "x^{2} + a_{n}"],
  ["Roots and Greek", String.raw`\sqrt{x} + \alpha`],
  ["Integrals and sums", String.raw`\int_0^1 x\,dx \quad \sum_{i=1}^n i`],
  ["Matrices", String.raw`\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}`],
  ["Operators", String.raw`\times \div \pm \le \sin \log`],
  ["Chemistry", String.raw`\ce{2 H2 + O2 -> 2 H2O}`],
];

export function QuestionNotes({ label, note, onChange }: {
  label: string; note: string; onChange: (note: string) => void;
}) {
  const [preview, setPreview] = useState(false);
  return (
    <details className="questionNotes">
      <summary>{note.trim() ? "Notes added" : "Notes"}</summary>
      <div className="actions noteModes" role="group" aria-label="Note mode">
        <button type="button" aria-pressed={!preview} onClick={() => setPreview(false)}>Edit</button>
        <button type="button" aria-pressed={preview} onClick={() => setPreview(true)}>Preview</button>
      </div>
      {preview ? (
        <div className="notePreview" aria-label={`Notes preview for question ${label}`}>
          {note.trim() ? <MathNote note={note} /> : <p className="sub">No notes added</p>}
        </div>
      ) : (
        <Field label="Notes">
          <textarea aria-label={`Notes for question ${label}`} rows={3} maxLength={4000}
            value={note} onChange={event => onChange(event.target.value)} />
        </Field>
      )}
      <details className="noteHelp">
        <summary>LaTeX help</summary>
        <p className="sub">Put commands inside math delimiters. Type <code>{String.raw`\$`}</code> for a literal dollar sign.</p>
        <dl>
          {examples.map(([name, syntax]) => (
            <div key={name}><dt>{name}</dt><dd><code>{syntax}</code></dd></div>
          ))}
        </dl>
        <a href="https://docs.mathjax.org/en/stable/input/tex/macros/index.html" target="_blank" rel="noreferrer">
          MathJax supported commands
        </a>
      </details>
    </details>
  );
}

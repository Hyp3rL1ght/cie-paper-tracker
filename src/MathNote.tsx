import { memo, useEffect, useMemo, useState } from "react";
import { literalNoteText, noteMathParts } from "./noteMath";
import type { RenderedNotePart } from "./noteMathSvg";

export const MathNote = memo(function MathNote({ note }: { note: string }) {
  const parts = useMemo(() => noteMathParts(note), [note]);
  const hasMath = parts.some(part => part.kind !== "text");
  const [result, setResult] = useState<{ note: string; parts: RenderedNotePart[] }>();

  useEffect(() => {
    if (!hasMath) return;
    let current = true;
    void import("./noteMathSvg").then(renderer => {
      if (current) setResult({ note, parts: renderer.renderNoteMath(parts) });
    }).catch(() => {
      if (current) setResult({ note, parts: parts.map(part =>
        part.kind === "text" ? part : { ...part, vector: null }) });
    });
    return () => { current = false; };
  }, [hasMath, note, parts]);

  if (!hasMath) return <p className="noteText">{literalNoteText(note)}</p>;
  if (result?.note !== note) return <p className="noteText">{note}</p>;

  return <div className="noteText">
    {result.parts.map((part, index) => {
      if (part.kind === "text") return literalNoteText(part.raw);
      const vector = part.vector;
      const display = part.kind === "display";
      if (!vector) return (
        <span key={index} className={display ? "mathDisplay" : undefined}>
          <span>{part.raw}</span> <small className="sub">Equation could not be rendered.</small>
        </span>
      );
      return (
        <span key={index} className={display ? "mathDisplay" : "mathInline"}
          style={display ? undefined : { verticalAlign: `${-(vector.y + vector.height) / 1000}em` }}>
          <svg xmlns="http://www.w3.org/2000/svg"
            width={`${vector.width / 1000}em`} height={`${vector.height / 1000}em`}
            viewBox={`${vector.x} ${vector.y} ${vector.width} ${vector.height}`}
            role="img" aria-label={part.tex} fill="currentColor"
            dangerouslySetInnerHTML={{ __html: vector.body }} />
        </span>
      );
    })}
  </div>;
});

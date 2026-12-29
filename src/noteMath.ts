export type NotePart =
  | { kind: "text"; raw: string }
  | { kind: "inline" | "display"; raw: string; tex: string };

export type MathPart = Exclude<NotePart, { kind: "text" }>;

function escaped(value: string, index: number) {
  let start = index;
  while (start > 0 && value[start - 1] === "\\") start--;
  return (index - start) % 2 === 1;
}

export function noteMathParts(value: string): NotePart[] {
  if (!value.includes("$")) return [{ kind: "text", raw: value }];
  const parts: NotePart[] = [];
  let textStart = 0;
  for (let i = 0; i < value.length; i++) {
    if (value[i] !== "$") continue;
    let size = 1;
    while (value[i + size] === "$") size++;
    const start = i;
    i += size - 1;
    if (size > 2 || escaped(value, start)) continue;
    const body = i + 1;
    if (size === 1 && (!value[body] || /\s/.test(value[body]))) continue;
    for (let end = body; end < value.length; end++) {
      if (size === 1 && /[\r\n]/.test(value[end])) break;
      if (value[end] !== "$" || escaped(value, end)) continue;
      let closing = 1;
      while (value[end + closing] === "$") closing++;
      if (size === 2 && closing === 1) continue;
      if (closing !== size || end === body) break;
      // An inline closer cannot follow whitespace or start a new price.
      if (size === 1 && (/\s/.test(value[end - 1]) || /\d/.test(value[end + 1] ?? ""))) break;
      const tex = value.slice(body, end);
      if (!tex.trim()) break;
      if (textStart < start) parts.push({ kind: "text", raw: value.slice(textStart, start) });
      textStart = end + size;
      parts.push({ kind: size === 1 ? "inline" : "display", raw: value.slice(start, textStart), tex });
      i = textStart - 1;
      break;
    }
  }
  if (textStart < value.length || !parts.length) parts.push({ kind: "text", raw: value.slice(textStart) });
  return parts;
}

export function literalNoteText(raw: string) {
  return raw.replace(/(\\+)\$/g, (match, slashes: string) =>
    slashes.length % 2 ? slashes.slice(1) + "$" : match);
}

export function noteMarkdown(note: string) {
  const parts = noteMathParts(note);
  if (parts.every(part => part.kind === "text")) {
    const fence = "~".repeat(Math.max(3, ...[...note.matchAll(/~+/g)].map(match => match[0].length + 1)));
    return `${fence}text\n${note}\n${fence}`;
  }
  return parts.map(part => {
    if (part.kind === "inline") return part.raw;
    if (part.kind === "display") return `\n\n${part.raw}\n\n`;
    return literalNoteText(part.raw)
      .replace(/[\\`*_<>\[\]~&$|#]/g, "\\$&")
      .replace(/(^|\n)([ \t]*)([-+]|\d+[.)])(?=[ \t])/g, (_match, start, space, marker: string) =>
        start + space + marker.replace(/[-+.)]/, "\\$&"))
      .replace(/\r?\n/g, "  \n");
  }).join("").trim();
}

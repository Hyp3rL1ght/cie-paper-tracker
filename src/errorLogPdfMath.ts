import type { Content } from "pdfmake/interfaces";
import { literalNoteText, type NotePart } from "./noteMath.ts";
import { equationSvg, renderNoteMath, type EquationSvg, type RenderedNotePart } from "./noteMathSvg.ts";

export const pdfNoteWidth = 499;
const fontSize = 10;
const inset = 0.75;
const lineWidth = pdfNoteWidth - 2 * inset;
const equationColor = "#202020";

type Block = { content: Content; height: number };
type Run = { x: number; text: string } | { x: number; vector: EquationSvg; scale: number };

function xml(value: string) {
  return value.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

function svgDrawing(width: number, height: number, body: string) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}">${body}</svg>`;
}

function graphic(vector: EquationSvg, scale: number, x: number, baseline: number) {
  return `<g transform="translate(${x - vector.x * scale},${baseline}) scale(${scale})">${vector.body.replaceAll("currentColor", equationColor)}</g>`;
}

function displayEquation(part: Exclude<RenderedNotePart, { kind: "text" }>, vector: EquationSvg): Block {
  const defaultScale = 0.013;
  const drawing = vector.width * defaultScale > lineWidth ? equationSvg(part, true) ?? vector : vector;
  const scale = Math.min(defaultScale, lineWidth / drawing.width, 520 / drawing.height);
  const width = drawing.width * scale;
  const height = drawing.height * scale;
  const body = graphic(drawing, scale, (pdfNoteWidth - width) / 2, -drawing.y * scale + 1);
  return {
    content: { svg: svgDrawing(pdfNoteWidth, height + 2, body), margin: [0, 4, 0, 4] },
    height: height + 10,
  };
}

export function layoutMathNote(parts: RenderedNotePart[], formatText: (value: string) => string,
  measure: (text: string) => number): Block[] {
  const blocks: Block[] = [];
  let runs: Run[] = [];
  let x = 0;
  let prose = "";
  let spaces = "";

  function finishProse() {
    if (!prose) return;
    runs.push({ x, text: prose });
    x += measure(prose);
    prose = "";
  }

  function finishLine(keepEmpty = false) {
    finishProse();
    if (runs.length) {
      let ascent = fontSize;
      let descent = 3;
      for (const run of runs) if ("vector" in run) {
        ascent = Math.max(ascent, -run.vector.y * run.scale);
        descent = Math.max(descent, (run.vector.y + run.vector.height) * run.scale);
      }
      const baseline = ascent + 1;
      const height = baseline + descent + 1;
      const body = runs.map(run => {
        if ("vector" in run) return graphic(run.vector, run.scale, run.x + inset, baseline);
        // The PDF SVG renderer trims leading spaces even with xml:space.
        const leading = run.text.match(/^\s+/u)?.[0] ?? "";
        const start = run.x + inset + measure(leading);
        return `<text xml:space="preserve" x="${start}" y="${baseline}" font-family="DejaVu" font-size="${fontSize}" fill="${equationColor}">${xml(run.text.slice(leading.length))}</text>`;
      }).join("");
      blocks.push({ content: { svg: svgDrawing(pdfNoteWidth, height, body) }, height });
    } else if (keepEmpty) {
      blocks.push({ content: { text: " ", fontSize }, height: 13 });
    }
    runs = [];
    x = 0;
    spaces = "";
  }

  function appendText(value: string) {
    for (const token of value.replace(/\r\n?/g, "\n").match(/\n|[^\S\n]+|\S+/gu) ?? []) {
      if (token === "\n") finishLine(true);
      else if (!token.trim()) spaces += token;
      else {
        if (x + measure(prose + spaces + token) > lineWidth && (x || prose)) finishLine();
        if (measure(spaces + token) <= lineWidth) {
          prose += spaces + token;
        } else {
          for (const point of spaces + token) {
            if (measure(prose + point) > lineWidth) finishLine();
            prose += point;
          }
        }
        spaces = "";
      }
    }
  }

  let afterDisplay = false;
  for (const part of parts) {
    if (part.kind === "text") {
      const literal = literalNoteText(part.raw);
      appendText(formatText(afterDisplay ? literal.replace(/^[ \t]*\r?\n/, "") : literal));
      afterDisplay = false;
    } else if (part.vector && (part.kind === "display" ||
      Math.max(part.vector.width, part.vector.height) * fontSize / 1000 > lineWidth)) {
      finishLine();
      blocks.push(displayEquation(part, part.vector));
      afterDisplay = true;
    } else if (part.vector) {
      const scale = fontSize / 1000;
      if (x + measure(prose + spaces) + part.vector.width * scale > lineWidth) finishLine();
      prose += spaces;
      spaces = "";
      finishProse();
      runs.push({ x, vector: part.vector, scale });
      x += part.vector.width * scale;
      afterDisplay = false;
    } else {
      if (part.kind === "display") finishLine();
      const raw = part.raw;
      appendText(formatText(`${raw} [Equation could not be rendered]`));
      if (part.kind === "display") finishLine();
      afterDisplay = part.kind === "display";
    }
  }
  finishLine();
  return blocks;
}

export async function pdfMathNotes(fontUrl: string, formatText: (value: string) => string) {
  const font = await new FontFace("CiePdfNote", `url("${fontUrl}")`).load();
  document.fonts.add(font);
  const context = document.createElement("canvas").getContext("2d");
  if (!context) throw Error("Could not measure note text");
  context.font = `${fontSize}px CiePdfNote`;
  return {
    render: (parts: NotePart[]) => layoutMathNote(renderNoteMath(parts), formatText, text => context.measureText(text).width),
    release: () => { document.fonts.delete(font); },
  };
}

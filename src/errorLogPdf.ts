import pdfMake from "pdfmake/build/pdfmake";
import type { Content, TDocumentDefinitions } from "pdfmake/interfaces";
import { emptyReportNote, type ErrorLogReport } from "./errorLogReport";
import regularUrl from "./exportFonts/DejaVuSans.ttf?url";
import boldUrl from "./exportFonts/DejaVuSans-Bold.ttf?url";
import regularRanges from "./exportFonts/regular-ranges.txt?raw";
import boldRanges from "./exportFonts/bold-ranges.txt?raw";
import { literalNoteText, noteMathParts, type NotePart } from "./noteMath";
import type { pdfMathNotes } from "./errorLogPdfMath";

function textFormatter(ranges: string) {
  const intervals = ranges.trim().split(/\s+/).map(range => range.split("-").map(value => parseInt(value, 16)));
  return (text: string) => Array.from(text, character => {
    if (character === "\n" || character === "\r") return character;
    if (character === "\t") return "    ";
    const point = character.codePointAt(0)!;
    if (intervals.some(([first, last = first]) => point >= first && point <= last)) return character;
    return `[U+${point.toString(16).toUpperCase().padStart(4, "0")}]`;
  }).join("");
}

const regular = textFormatter(regularRanges);
const bold = textFormatter(boldRanges);

function paragraph(value: string, spacing = 3): Content {
  // Keep natural word wrapping, while allowing long URLs and formula strings to wrap.
  const parts = regular(value).split(/(\S{45,})/u);
  return { text: parts.map((text, index) => index % 2 ? { text, wordBreak: "break-all" } : text), margin: [0, spacing, 0, 0] };
}

type RenderMathNote = Awaited<ReturnType<typeof pdfMathNotes>>["render"];

function makeDocument(report: ErrorLogReport, parsedNotes: Map<string, NotePart[]>, renderMath?: RenderMathNote): TDocumentDefinitions {
  const content: Content[] = [
    { text: report.title, style: "title" },
    { text: regular(report.metadata.join("\n")), style: "secondary", margin: [0, 0, 0, 10] },
  ];
  if (report.summary.length) {
    content.push({
      unbreakable: true,
      stack: [{ text: "Summary", style: "topic" }, { text: report.summary.join("   ·   "), margin: [0, 0, 0, 6] }],
    });
  }
  for (const [subjectIndex, subject] of report.subjects.entries()) {
    subject.topics.forEach((topic, topicIndex) => {
      topic.entries.forEach((entry, index) => {
        const gap = subjectIndex || topicIndex || index ? 9 : 0;
        const header: Content[] = [];
        if (index === 0) {
          if (topicIndex === 0) header.push({ text: bold(subject.label), style: "subject" });
          header.push({ text: bold(topic.label), style: "topic" });
        } else {
          header.push({ canvas: [{ type: "line", x1: 0, y1: 0, x2: 499, y2: 0, lineWidth: 0.5, lineColor: "#c8c8c8" }], margin: [0, 0, 0, 6] });
        }
        header.push({ text: bold(entry.heading), style: "question" });
        header.push({ text: regular(entry.details.join("\n")), style: "secondary" });
        const parsed = parsedNotes.get(entry.note);
        if (parsed && renderMath) {
          const blocks = renderMath(parsed);
          const compact = blocks.reduce((height, block) => height + block.height, 0) <= 420;
          if (!compact && blocks.length) header.push(blocks.shift()!.content);
          content.push({
            unbreakable: compact,
            margin: [0, gap, 0, 0],
            stack: [...(compact ? header : [{ unbreakable: true, stack: header }]), ...blocks.map(block => block.content)],
          });
          return;
        }
        const note = literalNoteText(entry.note);
        const lines = note.split(/\r?\n/);
        const compact = lines.reduce((sum, line) => sum + Math.max(1, Math.ceil(line.length / 36)), 0) <= 32;
        const firstLine = !compact && lines.length > 1 && lines[0].length <= 150 ? lines.shift() : undefined;
        if (firstLine !== undefined) header.push(paragraph(firstLine));
        content.push({
          unbreakable: compact,
          margin: [0, gap, 0, 0],
          stack: [
            ...(compact ? header : [{ unbreakable: true, stack: header }]),
            note ? paragraph(firstLine === undefined ? note : lines.join("\n"), firstLine === undefined ? 3 : 0)
              : { text: emptyReportNote, style: "secondary", margin: [0, 3, 0, 0] },
          ],
        });
      });
    });
  }
  return {
    content,
    pageSize: "A4",
    pageOrientation: "portrait",
    pageMargins: [48, 42, 48, 46],
    info: { title: report.title },
    defaultStyle: { font: "DejaVu", fontSize: 10, color: "#202020" },
    styles: {
      title: { fontSize: 23, bold: true, margin: [0, 0, 0, 10] },
      subject: { fontSize: 16, bold: true, margin: [0, 12, 0, 5] },
      topic: { fontSize: 13, bold: true, margin: [0, 7, 0, 6] },
      question: { fontSize: 10.5, bold: true, margin: [0, 0, 0, 2] },
      secondary: { fontSize: 8.5, color: "#454545" },
    },
    footer: (page, pages) => ({
      text: `Page ${page} of ${pages}`, style: "secondary", alignment: "right", margin: [48, 10, 48, 0],
    }),
  };
}

export async function errorLogPdf(report: ErrorLogReport) {
  const normal = new URL(regularUrl, location.href).href;
  const boldFont = new URL(boldUrl, location.href).href;
  pdfMake.setUrlAccessPolicy(url => url === normal || url === boldFont);
  pdfMake.setUrlResourceCaching(true);
  pdfMake.addFonts({ DejaVu: { normal, bold: boldFont } });
  const parsed = new Map<string, NotePart[]>();
  for (const subject of report.subjects) for (const topic of subject.topics) for (const { note } of topic.entries) {
    if (!note.includes("$") || parsed.has(note)) continue;
    const parts = noteMathParts(note);
    if (parts.some(part => part.kind !== "text")) parsed.set(note, parts);
  }
  const math = parsed.size ? await (await import("./errorLogPdfMath")).pdfMathNotes(normal, regular) : undefined;
  try {
    return await pdfMake.createPdf(makeDocument(report, parsed, math?.render)).getBlob();
  } finally {
    math?.release();
  }
}

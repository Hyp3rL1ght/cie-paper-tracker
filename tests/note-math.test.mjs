import test from "node:test";
import assert from "node:assert/strict";
import { noteMathParts, literalNoteText, noteMarkdown } from "../src/noteMath.ts";
import { equationSvg, renderNoteMath } from "../src/noteMathSvg.ts";
import { layoutMathNote } from "../src/errorLogPdfMath.ts";

const formula = (tex, kind = "inline") => ({
  kind, tex, raw: kind === "inline" ? `$${tex}$` : `$$${tex}$$`,
});

test("recognized delimiters preserve original TeX and mixed multiline prose", () => {
  const integral = String.raw`\int_0^1 x^2\,dx`;
  const source = `First $x_i^2$.\n$$\n${integral}\n$$\nLast`;
  const parts = noteMathParts(source);
  assert.deepEqual(parts, [
    { kind: "text", raw: "First " }, formula("x_i^2"),
    { kind: "text", raw: ".\n" }, formula(`\n${integral}\n`, "display"),
    { kind: "text", raw: "\nLast" },
  ]);
  assert.equal(parts.map(part => part.raw).join(""), source);
});

test("prices, escaped dollars and unmatched delimiters remain literal", () => {
  const plain = String.raw`$5.50, $10 and \$x\$; not closed: $a`;
  assert.deepEqual(noteMathParts(plain), [{ kind: "text", raw: plain }]);
  assert.equal(literalNoteText(plain), "$5.50, $10 and $x$; not closed: $a");
  assert.deepEqual(noteMathParts("It was $5, now $10. Try $2+x$.").filter(part => part.kind !== "text"), [formula("2+x")]);
  assert.ok(noteMathParts("Try $bad\nNext line").every(part => part.kind === "text"));
  assert.ok(noteMathParts("left $$$x$$$ right").every(part => part.kind === "text"));
});

test("Markdown leaves equations editable and escapes only accompanying prose", () => {
  const matrix = String.raw`\begin{bmatrix} a & b \\ c & d \end{bmatrix}`;
  const source = `Cost $4. [literal] *text*. Use ${formula(String.raw`\frac{x_i}{y}`).raw}.\n${formula(matrix, "display").raw}`;
  const result = noteMarkdown(source);
  assert.ok(result.includes(formula(String.raw`\frac{x_i}{y}`).raw));
  assert.ok(result.includes(formula(matrix, "display").raw));
  assert.ok(result.includes(String.raw`\$4. \[literal\] \*text\*`));
  assert.ok(noteMarkdown("No expressions\n~~~\nEnd").startsWith("~~~~text\n"));
});

test("MathJax generates standalone vector paths for the supported examples", () => {
  for (const tex of [
    String.raw`\frac{\alpha_i}{\sqrt{x^2+1}}`,
    String.raw`\int_0^1 x^2\,dx + \sum_{i=1}^n i`,
    String.raw`\begin{bmatrix}1 & 2 \\ 3 & 4\end{bmatrix}`,
    String.raw`\ce{SO4^2- + Ba^2+ -> BaSO4 v}`,
  ]) {
    const vector = equationSvg(formula(tex, "display"));
    assert.ok(vector?.body.includes("<path "));
    assert.doesNotMatch(vector.body, /<(?:text|image|use|script)\b|\b(?:href|style)=/);
    assert.ok(vector.width > 0 && vector.height > 0);
  }
});

test("invalid, unsafe and overly large expressions keep their visible source", () => {
  for (const tex of [
    String.raw`\frac{1}{`,
    String.raw`\href{https://example.invalid}{x}`,
    String.raw`\require{html}`,
    String.raw`\includegraphics{https://example.invalid/figure}`,
    String.raw`\rule{80000em}{1em}`,
    "x".repeat(2001),
  ]) {
    const input = formula(tex);
    assert.deepEqual(renderNoteMath([input]), [{ ...input, vector: null }]);
  }
});

test("PDF layout wraps long equations and preserves selectable surrounding text", () => {
  const wide = Array.from({ length: 49 }, (_, i) => String.raw`\frac{x_{${i}}}{\sqrt 2}`).join("+");
  const part = formula(wide, "display");
  const natural = equationSvg(part);
  const wrapped = equationSvg(part, true);
  assert.ok(wrapped.width < natural.width && wrapped.height > natural.height);
  const input = noteMathParts(`Before $x^2$ after\n${part.raw}\nLast $\\oops{x}$`);
  const blocks = layoutMathNote(renderNoteMath(input), text => text, text => text.length * 5);
  const pdf = blocks.map(block => block.content.svg ?? "").join("\n");
  assert.match(pdf, /<text[^>]*>Before <\/text>.*<path .*<text[^>]*>after<\/text>/);
  assert.match(pdf, /Equation could not be rendered/);
  assert.match(pdf, /\$\\oops\{x\}\$/);
  assert.ok(blocks.every(block => block.height > 0 && block.height < 540));
});

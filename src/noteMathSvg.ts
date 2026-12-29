import { mathjax } from "@mathjax/src/js/mathjax.js";
import { TeX } from "@mathjax/src/js/input/tex.js";
import { SVG } from "@mathjax/src/js/output/svg.js";
import { liteAdaptor } from "@mathjax/src/js/adaptors/liteAdaptor.js";
import { LiteElement } from "@mathjax/src/js/adaptors/lite/Element.js";
import { RegisterHTMLHandler } from "@mathjax/src/js/handlers/html.js";
import { MathJaxMhchemFontExtension } from "@mathjax/mathjax-mhchem-font-extension/js/svg.js";
import { MathJaxNewcmFont } from "@mathjax/mathjax-newcm-font/js/svg.js";
import "@mathjax/mathjax-newcm-font/js/svg/dynamic/calligraphic.js";
import "@mathjax/src/js/input/tex/base/BaseConfiguration.js";
import "@mathjax/src/js/input/tex/ams/AmsConfiguration.js";
import "@mathjax/src/js/input/tex/mhchem/MhchemConfiguration.js";
import type { MathPart, NotePart } from "./noteMath.ts";

export type EquationSvg = { x: number; y: number; width: number; height: number; body: string };
export type RenderedNotePart = { kind: "text"; raw: string }
  | (MathPart & { vector: EquationSvg | null });

const adaptor = liteAdaptor();
RegisterHTMLHandler(adaptor);

class NoteSvgFont extends MathJaxNewcmFont {
  constructor(...options: ConstructorParameters<typeof MathJaxNewcmFont>) {
    super(...options);
    // The imported module registers glyph data. Apply it to each SVG font
    // before synchronous conversion can request it from a dynamic loader.
    NoteSvgFont.dynamicFiles.calligraphic.setup(this);
  }
}

function renderer(wrap: boolean) {
  const output = new SVG({
    fontData: NoteSvgFont,
    fontCache: "none",
    displayOverflow: wrap ? "linebreak" : "overflow",
    linebreaks: { inline: false, width: "36em" },
  });
  output.addExtension(MathJaxMhchemFontExtension);
  return mathjax.document("", {
    InputJax: new TeX({
      // Explicit packages only. The component loader, HTML, autoload and require are absent.
      packages: ["base", "ams", "mhchem"],
      maxBuffer: 2048,
      maxTemplateSubtitutions: 1000,
      formatError(_jax: unknown, error: Error) { throw error; },
    }),
    OutputJax: output,
  });
}

const normal = renderer(false);
const wrapped = renderer(true);
const cache = new Map<string, EquationSvg | null>();
const shapes = new Set(["g", "path", "rect", "line", "polyline", "polygon", "circle", "ellipse"]);
const numeric = new Set([
  "x", "y", "x1", "x2", "y1", "y2", "width", "height", "r", "rx", "ry", "cx", "cy",
  "points", "stroke-width", "stroke-miterlimit", "stroke-dasharray", "stroke-dashoffset",
  "opacity", "fill-opacity", "stroke-opacity",
]);

function safeAttribute(name: string, value: string) {
  if (numeric.has(name)) return /^[\d.eE,+\s%-]+$/.test(value);
  if (name === "d") return /^[\d.a-zA-Z,+\s-]+$/.test(value);
  if (name === "transform") return /^(?:(?:matrix|translate|scale|rotate|skewX|skewY)\([\d.eE,+\s-]+\)\s*)+$/.test(value);
  if (name === "fill" || name === "stroke") return /^(?:none|currentColor|black|white|#[\da-f]{3,8})$/i.test(value);
  if (name === "stroke-linecap") return /^(?:butt|round|square)$/.test(value);
  if (name === "stroke-linejoin") return /^(?:miter|round|bevel)$/.test(value);
  if (name === "fill-rule") return /^(?:nonzero|evenodd)$/.test(value);
  return false;
}

function render(tex: string, display: boolean, wrap: boolean): EquationSvg | null {
  if (tex.length > 2000 ||
      [...tex.matchAll(/([+-]?(?:\d*\.\d+|\d+))\s*(?:pt|em|ex|mu|cm|mm|in|pc|bp|dd|cc|sp)\b/g)]
        .some(match => Math.abs(Number(match[1])) > 80)) return null;
  try {
    const document = wrap ? wrapped : normal;
    const node = document.convert(tex, { display, em: 16, ex: 8, containerWidth: 576 });
    if (!(node instanceof LiteElement)) return null;
    const svg = adaptor.firstChild(node);
    if (!(svg instanceof LiteElement) || adaptor.kind(svg) !== "svg") return null;
    const [x, y, width, height] = String(adaptor.getAttribute(svg, "viewBox")).split(/\s+/).map(Number);
    if (![x, y, width, height].every(Number.isFinite) || width <= 0 || height <= 0 ||
        width > 2_000_000 || height > 500_000) return null;

    // Rebuild the output from vector primitives, without passing through CSS,
    // external references, IDs, fallback text, or any untrusted markup.
    let elements = 0;
    function shape(child: unknown): string {
      if (!(child instanceof LiteElement) || !shapes.has(adaptor.kind(child)) || ++elements > 1800)
        throw Error("Unsupported equation drawing");
      const tag = adaptor.kind(child);
      const attributes = adaptor.allAttributes(child)
        .filter(({ name, value }) => safeAttribute(name, value))
        .map(({ name, value }) => ` ${name}="${value}"`).join("");
      return `<${tag}${attributes}>${adaptor.childNodes(child).map(shape).join("")}</${tag}>`;
    }
    const body = adaptor.childNodes(svg).map(shape).join("");
    if (!/<(?:path|rect|line|polyline|polygon|circle|ellipse)\b/.test(body)) return null;
    return { x, y, width, height, body };
  } catch {
    return null;
  }
}

export function equationSvg(part: MathPart, wrap = false) {
  const key = `${part.kind}/${wrap}/${part.tex}`;
  if (cache.has(key)) {
    const found = cache.get(key)!;
    cache.delete(key);
    cache.set(key, found);
    return found;
  }
  const result = render(part.tex, wrap || part.kind === "display", wrap);
  if (cache.size === 128) cache.delete(cache.keys().next().value!);
  cache.set(key, result);
  return result;
}

export function renderNoteMath(parts: NotePart[]): RenderedNotePart[] {
  let count = 0;
  return parts.map(part => part.kind === "text" ? part
    : { ...part, vector: ++count <= 80 ? equationSvg(part) : null });
}

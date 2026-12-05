// What a screen reader gets from a PDF in Firefox: the structure tree and text that pdf.js (Firefox's PDF viewer)
// exposes to the accessibility tree. pdf.js maps H1-H6 to headings with a level, Figure to an image whose label is the
// alt text, L/LI to lists, Table/TH to tables with column headers, and passes /Lang on; text that no structure element
// reaches is not part of the tree.
//
// Run: node evaluation/screen-reader/screen_reader_view.mjs <list.csv> <out.jsonl> [shard] [shards]
// The list comes from evaluation/screen_reader_list.py; finished files are skipped, so the run can be stopped and
// started again. Install pdf.js first: cd evaluation/screen-reader && npm ci
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const here = import.meta.dirname;
const pdfjs = await import(pathToFileURL(path.join(here, "node_modules/pdfjs-dist/legacy/build/pdf.mjs")).href);
pdfjs.GlobalWorkerOptions.workerSrc = pathToFileURL(
  path.join(here, "node_modules/pdfjs-dist/legacy/build/pdf.worker.mjs")).href;
const STANDARD_FONTS = path.join(here, "node_modules/pdfjs-dist/standard_fonts/");

const [listPath, outPath, shardArg = "0", shardsArg = "1"] = process.argv.slice(2);
const shard = Number(shardArg), shards = Number(shardsArg);
const MAX_PAGES = 60;                 // pages read per file (larger files: the first 60)
const TIMEOUT_MS = 180000;
const GENERIC_ALT = /^\s*(image|picture|figure|fig\.?|graphic|photo|img|chart|diagram|logo|icon|untitled|alt text|bild|grafik|abbildung)?\s*\d*\s*[.:]?\s*$/i;

function parseCsv(text) {
  const [head, ...lines] = text.trim().split(/\r?\n/);
  const keys = head.split(",");
  return lines.map((line) => {
    // paths contain no commas in this data set; the list is written by make_list.py
    const cells = line.split(",");
    return Object.fromEntries(keys.map((k, i) => [k, cells[i]]));
  });
}

const rows = parseCsv(fs.readFileSync(listPath, "utf8"));
const done = new Set();
if (fs.existsSync(outPath)) {
  for (const line of fs.readFileSync(outPath, "utf8").split("\n")) {
    if (line.trim()) { const r = JSON.parse(line); done.add(`${r.run_id}|${r.version}`); }
  }
}

const clean = (s) => (s ?? "").replace(/\u0000/g, "").trim();

async function inspect(file) {
  const data = new Uint8Array(fs.readFileSync(file));
  const doc = await pdfjs.getDocument({ data, verbosity: 0, isEvalSupported: false, disableFontFace: true,
    standardFontDataUrl: STANDARD_FONTS }).promise;
  const meta = await doc.getMetadata().catch(() => ({}));
  const title = clean(meta?.metadata?.get?.("dc:title") || meta?.info?.Title);
  const lang = clean(meta?.info?.Language);
  const r = { pages: doc.numPages, pages_read: Math.min(doc.numPages, MAX_PAGES), structured: false,
    chars: 0, chars_reached: 0, chars_artifact: 0, headings: 0, heading_levels: [], heading_skips: 0,
    figures: 0, figures_alt: 0, figures_generic_alt: 0, tables: 0, tables_with_th: 0, lists: 0, links: 0,
    lang, title, elements_lang: 0 };
  let lastLevel = null;
  for (let p = 1; p <= r.pages_read; p++) {
    const page = await doc.getPage(p);
    const tree = await page.getStructTree().catch(() => null);
    const ids = new Set();
    const walk = (node, inTable) => {
      if (!node) return;
      if (node.type === "content" || node.type === "object") { ids.add(node.id); return; }
      const role = node.role;
      if (role && role !== "Root") r.structured = true;
      if (node.lang) r.elements_lang++;
      const m = /^H(\d+)$/.exec(role || "");
      if (m || role === "H") {
        const level = m ? Number(m[1]) : 2;
        r.headings++;
        if (!r.heading_levels.includes(level)) r.heading_levels.push(level);
        if (lastLevel !== null && level > lastLevel + 1) r.heading_skips++;
        lastLevel = level;
      }
      if (role === "Figure") {
        r.figures++;
        const alt = clean(node.alt);
        if (alt) { r.figures_alt++; if (GENERIC_ALT.test(alt)) r.figures_generic_alt++; }
      }
      if (role === "L") r.lists++;
      if (role === "Link") r.links++;
      if (role === "Table") {
        r.tables++;
        const hasTh = (n) => n && (n.role === "TH" || (n.children || []).some(hasTh));
        if (hasTh(node)) r.tables_with_th++;
      }
      for (const child of node.children || []) walk(child, inTable || role === "Table");
    };
    walk(tree, false);
    const text = await page.getTextContent({ includeMarkedContent: true });
    const stack = [];
    for (const item of text.items) {
      if (item.type === "beginMarkedContentProps" || item.type === "beginMarkedContent") {
        stack.push({ id: item.id ?? null, tag: item.tag ?? null });
      } else if (item.type === "endMarkedContent") {
        stack.pop();
      } else if (typeof item.str === "string") {
        const n = item.str.replace(/\s/g, "").length;
        if (!n) continue;
        if (stack.some((s) => s.tag === "Artifact")) { r.chars_artifact += n; continue; }
        r.chars += n;
        if (stack.some((s) => s.id && ids.has(s.id))) r.chars_reached += n;
      }
    }
    page.cleanup();
  }
  r.heading_levels.sort();
  await doc.destroy();
  return r;
}

const out = fs.createWriteStream(outPath, { flags: "a" });
let n = 0;
for (const [i, row] of rows.entries()) {
  if (i % shards !== shard || done.has(`${row.run_id}|${row.version}`)) continue;
  const base = { set: row.set, run_id: row.run_id, version: row.version, tagged_before: row.tagged_before === "True" };
  try {
    const result = await Promise.race([inspect(row.path),
      new Promise((_, reject) => setTimeout(() => reject(new Error("timeout")), TIMEOUT_MS))]);
    out.write(JSON.stringify({ ...base, ok: true, ...result }) + "\n");
  } catch (error) {
    out.write(JSON.stringify({ ...base, ok: false, error: String(error?.message || error).slice(0, 200) }) + "\n");
  }
  if (++n % 50 === 0) console.log(`shard ${shard}: ${n} files`);
}
await new Promise((resolve) => out.end(resolve));
console.log(`shard ${shard}: done, ${n} files`);
process.exit(0);          // the pdf.js worker would keep Node running

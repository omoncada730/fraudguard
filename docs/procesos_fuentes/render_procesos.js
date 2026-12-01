// Renderiza el modelo de procesos (HTML + mermaid) a PDF y a una PNG por diagrama.
const fs = require("fs");
const path = require("path");
const puppeteer = require("puppeteer-core");

const SRC = process.argv[2];          // modelo_procesos.html
const PDF = process.argv[3];          // PDF de salida
const IMG = process.argv[4];          // carpeta de PNG
const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";

const body = fs.readFileSync(SRC, "utf8");
const html = `<!doctype html><html lang="es" data-theme="light"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
@page { size: A4 landscape; margin: 12mm 12mm 14mm; }
@media print {
  section { break-before: page; margin-top: 0; }
  #general { break-before: auto; margin-top: 24px; }
  html, body { background: #fff !important; }
  .facts { break-inside: avoid; }
  nav, .legend { break-inside: avoid; }
  .diagram { break-inside: avoid; }
  .facts { margin: 10px 0; }
  .wrap { padding-block: 0 !important; }
  body { font-size: 13px; }
}
</style>
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>
</head><body>${body}
<script>
mermaid.initialize({ startOnLoad: false, theme: "base", securityLevel: "loose",
  themeVariables: { fontFamily: "Inter, Segoe UI, sans-serif", fontSize: "15px", primaryColor: "#ffffff",
    primaryBorderColor: "#52627a", lineColor: "#52627a", primaryTextColor: "#0f1e33" },
  flowchart: { htmlLabels: true, curve: "basis", useMaxWidth: true } });
Promise.all([document.fonts.load("14px Inter"), document.fonts.load("600 14px Inter")]).then(() => document.fonts.ready)
  .then(() => mermaid.run({ querySelector: "pre.mermaid" })).then(() => { window.__done = true; })
  .catch(e => { window.__err = String(e); window.__done = true; });
</script></body></html>`;

(async () => {
  const tmp = path.join(path.dirname(SRC), "_print.html");
  fs.writeFileSync(tmp, html, "utf8");
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage();
  await page.setViewport({ width: 1100, height: 900, deviceScaleFactor: 2 });
  await page.goto("file:///" + tmp.replace(/\\/g, "/"), { waitUntil: "networkidle0" });
  await page.waitForFunction("window.__done === true", { timeout: 60000 });
  const err = await page.evaluate("window.__err");
  if (err) throw new Error(err);
  await page.evaluate(() => document.fonts.ready);
  fs.mkdirSync(IMG, { recursive: true });
  const ids = await page.$$eval("section", els => els.map(e => e.id));
  for (const id of ids) {
    const el = await page.$(`#${id} .diagram`);
    await el.screenshot({ path: path.join(IMG, `proceso_${id.replace("m", "p")}.png`) });
  }
  await page.emulateMediaType("print");
  await page.pdf({ path: PDF, format: "A4", landscape: true, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  fs.unlinkSync(tmp);
  console.log("pdf + " + ids.length + " png");
})().catch(e => { console.error(e); process.exit(1); });

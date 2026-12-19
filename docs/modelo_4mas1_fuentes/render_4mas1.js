// Renderiza modelo_4mas1.html (diagramas mermaid) a PDF y a una PNG por diagrama.
// Uso: node render_4mas1.js <modelo_4mas1.html> <salida.pdf> <carpeta_png>
const fs = require("fs");
const path = require("path");
const puppeteer = require("puppeteer-core");
const [SRC, PDF, IMG] = process.argv.slice(2);
const CHROME = process.env.CHROME_PATH || "C:/Program Files/Google/Chrome/Application/chrome.exe";

(async () => {
  const browser = await puppeteer.launch({ executablePath: CHROME, headless: true });
  const page = await browser.newPage();
  await page.setViewport({ width: 1150, height: 900, deviceScaleFactor: 2 });
  await page.goto("file:///" + path.resolve(SRC).replace(/\\/g, "/"), { waitUntil: "networkidle0" });
  await page.addScriptTag({ url: "https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js" });
  const err = await page.evaluate(async () => {
    mermaid.initialize({ startOnLoad: false, theme: "base", securityLevel: "loose",
      themeVariables: { fontFamily: "Inter, Segoe UI, Arial, sans-serif", fontSize: "14px", primaryColor: "#f2f6fb",
        primaryBorderColor: "#52627a", lineColor: "#52627a", primaryTextColor: "#1d2b44",
        secondaryColor: "#fdf1e9", tertiaryColor: "#ffffff", noteBkgColor: "#fffbea", noteBorderColor: "#c9b96a",
        actorBkg: "#f2f6fb", actorBorder: "#52627a", signalColor: "#1d2b44", labelBoxBkgColor: "#f2f6fb" },
      flowchart: { htmlLabels: true, curve: "basis", useMaxWidth: true, nodeSpacing: 35, rankSpacing: 55 },
      sequence: { useMaxWidth: true, mirrorActors: false, actorMargin: 40, messageFontSize: 13 },
      class: { useMaxWidth: true }, state: { useMaxWidth: true } });
    try { await document.fonts.ready; await mermaid.run({ querySelector: "pre.mermaid" }); return null; }
    catch (e) { return String(e && e.message || e); }
  });
  if (err) throw new Error(err);
  fs.mkdirSync(IMG, { recursive: true });
  const ids = await page.$$eval(".diagram[id]", els => els.map(e => e.id));
  for (const id of ids) {
    const el = await page.$(`#${id}`);
    await el.screenshot({ path: path.join(IMG, `${id.replace(/^d-/, "4mas1_")}.png`) });
  }
  await page.emulateMediaType("print");
  await page.pdf({ path: PDF, landscape: true, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  console.log("pdf + " + ids.length + " png");
})().catch(e => { console.error(e); process.exit(1); });

// Renderiza el modelo de casos de uso (casos_uso.html + casos_uso.js) a PDF y a una PNG por diagrama.
// Uso: node render_casos_uso.js <casos_uso.html> <salida.pdf> <carpeta_png>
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
  await page.waitForFunction("window.__done === true", { timeout: 30000 });
  await page.evaluate(() => document.fonts.ready);
  fs.mkdirSync(IMG, { recursive: true });
  const keys = await page.$$eval(".diagram[data-d]", els => els.map(e => e.dataset.d));
  for (const k of keys) {
    const el = await page.$(`.diagram[data-d="${k}"]`);
    await el.screenshot({ path: path.join(IMG, `cu_${k}.png`) });
  }
  await page.emulateMediaType("print");
  await page.pdf({ path: PDF, landscape: true, printBackground: true, preferCSSPageSize: true });
  await browser.close();
  console.log("pdf + " + keys.length + " png");
})().catch(e => { console.error(e); process.exit(1); });

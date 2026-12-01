// Tema claro/oscuro según el sistema (Bootstrap 5.3 data-bs-theme)
(function () {
  const saved = localStorage.getItem("fg-theme");
  const dark = saved ? saved === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.setAttribute("data-bs-theme", dark ? "dark" : "light");
})();
function toggleTheme() {
  const cur = document.documentElement.getAttribute("data-bs-theme") === "dark" ? "light" : "dark";
  document.documentElement.setAttribute("data-bs-theme", cur);
  try { localStorage.setItem("fg-theme", cur); } catch (e) {}
  location.reload();
}

const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

function baseOptions(extra = {}) {
  const grid = css("--fg-grid"), muted = css("--fg-text-muted");
  return Object.assign({
    responsive: true, maintainAspectRatio: false, animation: false,
    interaction: { mode: "nearest", intersect: false },
    plugins: { legend: { labels: { color: muted, boxWidth: 12 } }, tooltip: { enabled: true } },
    scales: {
      x: { grid: { color: grid, drawTicks: false }, ticks: { color: muted }, border: { display: false } },
      y: { grid: { color: grid, drawTicks: false }, ticks: { color: muted }, border: { display: false } },
    },
  }, extra);
}

// Contribuciones SHAP de una alerta: barras horizontales, rojo = aumenta riesgo, azul = reduce
function shapChart(id, items) {
  const el = document.getElementById(id);
  if (!el || !items) return;
  const up = css("--fg-risk-up"), down = css("--fg-risk-down");
  new Chart(el, {
    type: "bar",
    data: {
      labels: items.map((i) => `${i.feature} = ${i.value ?? "—"}`),
      datasets: [{ label: "Contribución SHAP", data: items.map((i) => i.shap),
        backgroundColor: items.map((i) => (i.shap > 0 ? up : down)), borderRadius: 4, barThickness: 18 }],
    },
    options: baseOptions({ indexAxis: "y", plugins: { legend: { display: false },
      tooltip: { callbacks: { label: (c) => `${c.raw > 0 ? "+" : ""}${c.raw.toFixed(4)} (${c.raw > 0 ? "aumenta" : "reduce"} riesgo)` } } } }),
  });
}

function barChart(id, labels, datasets, extra = {}) {
  const el = document.getElementById(id);
  if (!el) return;
  datasets.forEach((d) => { d.borderRadius = d.borderRadius ?? 4; d.borderSkipped = "start"; });
  new Chart(el, { type: "bar", data: { labels, datasets }, options: baseOptions(extra) });
}

function prChart(id, curve) {
  const el = document.getElementById(id);
  if (!el || !curve) return;
  new Chart(el, {
    type: "line",
    data: { datasets: [{ label: "Precisión vs exhaustividad", data: curve.recall.map((r, i) => ({ x: r, y: curve.precision[i] })),
      borderColor: css("--fg-series-legit"), borderWidth: 2, pointRadius: 0, pointHitRadius: 8, tension: 0.1 }] },
    options: baseOptions({
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => `recall ${c.raw.x.toFixed(2)} · precisión ${c.raw.y.toFixed(2)}` } } },
      scales: {
        x: { type: "linear", min: 0, max: 1, title: { display: true, text: "Exhaustividad (recall)", color: css("--fg-text-muted") }, grid: { color: css("--fg-grid") }, ticks: { color: css("--fg-text-muted") } },
        y: { min: 0, max: 1.02, title: { display: true, text: "Precisión", color: css("--fg-text-muted") }, grid: { color: css("--fg-grid") }, ticks: { color: css("--fg-text-muted") } },
      },
    }),
  });
}

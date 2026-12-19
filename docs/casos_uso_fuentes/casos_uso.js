// Definición y dibujo (SVG) de los diagramas de casos de uso UML de FraudGuard.
// Se carga en casos_uso.html; cada <div class="diagram" data-d="ID"> recibe su SVG.
(function () {
  const NS = "http://www.w3.org/2000/svg";
  const INK = "#1d2b44", MUTED = "#52627a", FILL = "#f2f6fb", INC = "#1f5fa8", EXT = "#a4501b";

  // ---------- diagramas ----------
  const D = {
    actores: {
      w: 1100, h: 600, title: null,
      actors: [
        { id: "usr", name: "Usuario autenticado", x: 550, y: 90, abstract: true },
        { id: "ana", name: "Analista de fraude", x: 330, y: 260 },
        { id: "aud", name: "Auditor", x: 770, y: 260 },
        { id: "jef", name: "Jefe de riesgo", x: 550, y: 400 },
        { id: "adm", name: "Administrador", x: 550, y: 540 },
        { id: "ext", name: "Sistema transaccional", stereo: "sistema externo", x: 120, y: 260 },
        { id: "wrk", name: "Worker de entrenamiento", stereo: "sistema", x: 980, y: 400 },
      ],
      uc: [],
      links: [
        { a: "ana", b: "usr", t: "gen" }, { a: "aud", b: "usr", t: "gen" },
        { a: "jef", b: "ana", t: "gen" }, { a: "jef", b: "aud", t: "gen" },
        { a: "adm", b: "jef", t: "gen" },
      ],
    },

    general: {
      w: 1100, h: 640, title: "Sistema FraudGuard",
      box: { x: 230, y: 30, w: 640, h: 575 },
      packages: [
        { id: "pA", x: 250, y: 200, w: 290, h: 150, name: "Acceso y usuarios",
          items: ["CU-01 Iniciar sesión", "CU-02 Verificar código TOTP", "CU-03 Configurar 2FA",
                  "CU-04 Crear usuario", "CU-05 Activar / desactivar usuario", "CU-06 Registrar en bitácora"] },
        { id: "pB", x: 560, y: 200, w: 290, h: 150, name: "Gestión de datos",
          items: ["CU-07 Subir dataset", "CU-08 Validar esquema y perfilar", "CU-09 Analizar CSV previo",
                  "CU-10 Registrar desde análisis", "CU-11 Ampliar con retroalimentación", "CU-12 Consultar datasets"] },
        { id: "pD", x: 250, y: 395, w: 290, h: 185, name: "Evaluación y alertas",
          items: ["CU-21 Evaluar transacción", "CU-22 Evaluar lote CSV", "CU-23 Ingerir micro-lote",
                  "CU-24 Puntuar transacción", "CU-25 Generar alerta", "CU-26 Explicar con SHAP",
                  "CU-27 Calcular deriva", "CU-28..30 Cola, detalle y resolución"] },
        { id: "pC", x: 560, y: 395, w: 290, h: 185, name: "Modelado",
          items: ["CU-13 Definir configuración", "CU-14 Consultar catálogo", "CU-15 Solicitar entrenamiento",
                  "CU-16 Ejecutar entrenamiento", "CU-17 Evaluar y fijar umbral", "CU-18 Comparar modelos",
                  "CU-19 Promover modelo", "CU-20 Forzar promoción"] },
        { id: "pE", x: 250, y: 75, w: 600, h: 90, name: "Monitoreo y auditoría",
          items: ["CU-31 Consultar tablero de indicadores", "CU-32 Revisar informes de deriva",
                  "CU-33 Consultar bitácora", "CU-34 Verificar integridad de la bitácora"], cols: 2 },
      ],
      actors: [
        { id: "usr", name: "Usuario autenticado", x: 100, y: 175, abstract: true },
        { id: "adm", name: "Administrador", x: 100, y: 330 },
        { id: "ana", name: "Analista de fraude", x: 100, y: 460 },
        { id: "ext", name: "Sistema transaccional", stereo: "sistema externo", x: 100, y: 580 },
        { id: "aud", name: "Auditor", x: 1000, y: 135 },
        { id: "jef", name: "Jefe de riesgo", x: 1000, y: 310 },
        { id: "wrk", name: "Worker de entrenamiento", stereo: "sistema", x: 1000, y: 520 },
      ],
      uc: [],
      links: [
        { a: "usr", b: "pE" }, { a: "usr", b: "pA" }, { a: "adm", b: "pA" },
        { a: "ana", b: "pD" }, { a: "ext", b: "pD" }, { a: "aud", b: "pE" },
        { a: "jef", b: "pB" }, { a: "jef", b: "pC", bp: [850, 440] }, { a: "wrk", b: "pC" },
      ],
    },

    acceso: {
      w: 1100, h: 560, title: "FraudGuard · Acceso y usuarios",
      box: { x: 230, y: 30, w: 720, h: 505 },
      actors: [
        { id: "usr", name: "Usuario autenticado", x: 105, y: 170, abstract: true },
        { id: "adm", name: "Administrador", x: 105, y: 430 },
      ],
      uc: [
        { id: "CU-01", l: "Iniciar sesión", x: 420, y: 110 },
        { id: "CU-02", l: "Verificar código\nTOTP", x: 770, y: 110 },
        { id: "CU-03", l: "Configurar segundo\nfactor (2FA)", x: 420, y: 230 },
        { id: "CU-04", l: "Crear usuario", x: 420, y: 370 },
        { id: "CU-05", l: "Activar o desactivar\nusuario", x: 420, y: 480 },
        { id: "CU-06", l: "Registrar evento\nen bitácora", x: 770, y: 330 },
      ],
      links: [
        { a: "usr", b: "CU-01" }, { a: "usr", b: "CU-03" },
        { a: "adm", b: "CU-04" }, { a: "adm", b: "CU-05" },
        { a: "adm", b: "usr", t: "gen" },
        { a: "CU-02", b: "CU-01", t: "ext", c: "2FA activo" },
        { a: "CU-01", b: "CU-06", t: "inc" }, { a: "CU-03", b: "CU-06", t: "inc" },
        { a: "CU-04", b: "CU-06", t: "inc" }, { a: "CU-05", b: "CU-06", t: "inc" },
      ],
    },

    datos: {
      w: 1100, h: 560, title: "FraudGuard · Gestión de datos",
      box: { x: 230, y: 30, w: 720, h: 505 },
      actors: [
        { id: "jef", name: "Jefe de riesgo", x: 105, y: 200 },
        { id: "usr", name: "Usuario autenticado", x: 105, y: 460, abstract: true },
      ],
      uc: [
        { id: "CU-07", l: "Subir dataset", x: 420, y: 95 },
        { id: "CU-08", l: "Validar esquema\ny perfilar", x: 775, y: 150 },
        { id: "CU-09", l: "Analizar CSV antes\nde registrarlo", x: 420, y: 215 },
        { id: "CU-10", l: "Registrar dataset\ndesde el análisis", x: 775, y: 290 },
        { id: "CU-11", l: "Ampliar dataset con\nretroalimentación", x: 420, y: 340 },
        { id: "CU-12", l: "Consultar datasets\ny muestra", x: 420, y: 465 },
      ],
      links: [
        { a: "jef", b: "CU-07" }, { a: "jef", b: "CU-09" }, { a: "jef", b: "CU-11" },
        { a: "usr", b: "CU-12" },
        { a: "CU-07", b: "CU-08", t: "inc" }, { a: "CU-09", b: "CU-08", t: "inc" },
        { a: "CU-10", b: "CU-09", t: "ext", c: "el usuario acepta" },
      ],
    },

    modelado: {
      w: 1100, h: 600, title: "FraudGuard · Modelado",
      box: { x: 230, y: 30, w: 650, h: 545 },
      actors: [
        { id: "jef", name: "Jefe de riesgo", x: 105, y: 230 },
        { id: "adm", name: "Administrador", x: 105, y: 500 },
        { id: "wrk", name: "Worker de entrenamiento", stereo: "sistema", x: 1000, y: 250 },
      ],
      uc: [
        { id: "CU-13", l: "Definir configuración\nde modelo", x: 400, y: 85 },
        { id: "CU-14", l: "Consultar catálogo\nde algoritmos", x: 720, y: 85 },
        { id: "CU-15", l: "Solicitar\nentrenamiento", x: 400, y: 195 },
        { id: "CU-16", l: "Ejecutar\nentrenamiento", x: 720, y: 230 },
        { id: "CU-17", l: "Evaluar en test y\nfijar umbral", x: 720, y: 350 },
        { id: "CU-18", l: "Comparar modelos\nentrenados", x: 400, y: 305 },
        { id: "CU-19", l: "Promover modelo\na activo", x: 400, y: 415 },
        { id: "CU-20", l: "Forzar promoción\ncon justificación", x: 740, y: 545 },
      ],
      links: [
        { a: "jef", b: "CU-13" }, { a: "jef", b: "CU-15" }, { a: "jef", b: "CU-18" }, { a: "jef", b: "CU-19" },
        { a: "adm", b: "CU-20" }, { a: "adm", b: "jef", t: "gen" },
        { a: "wrk", b: "CU-16" },
        { a: "CU-13", b: "CU-14", t: "inc" }, { a: "CU-16", b: "CU-17", t: "inc" },
        { a: "CU-20", b: "CU-19", t: "ext", c: "no cumple criterios RNF-02" },
      ],
      notes: [{ x: 575, y: 127, w: 290, h: 62,
        text: "CU-15 deja un trabajo «queued» en la tabla\ntraining_jobs; el Worker lo toma de forma\natómica y ejecuta CU-16 (no es «include»)." }],
    },

    evaluacion: {
      w: 1200, h: 690, title: "FraudGuard · Evaluación y alertas", rx: 88,
      box: { x: 225, y: 25, w: 870, h: 640 },
      actors: [
        { id: "ana", name: "Analista de fraude", x: 100, y: 360 },
        { id: "ext", name: "Sistema\ntransaccional", stereo: "sistema externo", x: 1145, y: 320 },
      ],
      uc: [
        { id: "CU-21", l: "Evaluar transacción\nindividual", x: 355, y: 100 },
        { id: "CU-22", l: "Evaluar lote CSV", x: 355, y: 215 },
        { id: "CU-24", l: "Puntuar\ntransacción", x: 670, y: 165 },
        { id: "CU-25", l: "Generar alerta\npriorizada", x: 990, y: 70 },
        { id: "CU-26", l: "Explicar con SHAP", x: 990, y: 205 },
        { id: "CU-23", l: "Ingerir micro-lote", x: 990, y: 330 },
        { id: "CU-27", l: "Calcular deriva\n(PSI / KS)", x: 585, y: 330 },
        { id: "CU-28", l: "Consultar cola\nde alertas", x: 355, y: 420 },
        { id: "CU-29", l: "Revisar detalle\nde alerta", x: 355, y: 520 },
        { id: "CU-30", l: "Resolver alerta", x: 355, y: 615 },
        { id: "CU-06", l: "Registrar evento\nen bitácora", x: 800, y: 560 },
      ],
      links: [
        { a: "ana", b: "CU-21" }, { a: "ana", b: "CU-22" }, { a: "ana", b: "CU-28" },
        { a: "ana", b: "CU-29" }, { a: "ana", b: "CU-30" }, { a: "ext", b: "CU-23" },
        { a: "CU-21", b: "CU-24", t: "inc" }, { a: "CU-22", b: "CU-24", t: "inc" },
        { a: "CU-23", b: "CU-24", t: "inc" },
        { a: "CU-25", b: "CU-24", t: "ext", c: "p ≥ umbral" },
        { a: "CU-26", b: "CU-24", t: "ext", c: "prioridad alta" },
        { a: "CU-27", b: "CU-22", t: "ext", c: "lote ≥ 50 filas" },
        { a: "CU-27", b: "CU-23", t: "ext", c: "lote ≥ 50 filas", lp: 0.72 },
        { a: "CU-24", b: "CU-06", t: "inc", lp: 0.7 }, { a: "CU-30", b: "CU-06", t: "inc" },
      ],
    },

    monitoreo: {
      w: 1100, h: 540, title: "FraudGuard · Monitoreo y auditoría",
      box: { x: 230, y: 30, w: 720, h: 485 },
      actors: [
        { id: "usr", name: "Usuario autenticado", x: 105, y: 160, abstract: true },
        { id: "aud", name: "Auditor", x: 105, y: 410 },
      ],
      uc: [
        { id: "CU-31", l: "Consultar tablero\nde indicadores", x: 430, y: 100 },
        { id: "CU-32", l: "Revisar informes\nde deriva", x: 430, y: 215 },
        { id: "CU-33", l: "Consultar bitácora", x: 430, y: 355 },
        { id: "CU-34", l: "Verificar integridad\nde la bitácora", x: 430, y: 465 },
        { id: "CU-32b", l: "Ver PSI / KS\npor variable", x: 830, y: 215, noid: true },
        { id: "CU-33b", l: "Filtrar por actor,\nacción o entidad", x: 830, y: 355, noid: true },
      ],
      links: [
        { a: "usr", b: "CU-31" }, { a: "usr", b: "CU-32" },
        { a: "aud", b: "CU-33" }, { a: "aud", b: "CU-34" }, { a: "aud", b: "usr", t: "gen" },
        { a: "CU-32b", b: "CU-32", t: "ext", c: "elige un informe" },
        { a: "CU-33b", b: "CU-33", t: "ext", c: "aplica filtros" },
      ],
    },
  };

  // ---------- geometría ----------
  const RX = 98, RY = 33;
  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  function onEllipse(cx, cy, rx, ry, tx, ty) {
    const dx = tx - cx, dy = ty - cy;
    const t = 1 / Math.sqrt((dx / rx) ** 2 + (dy / ry) ** 2);
    return [cx + dx * t, cy + dy * t];
  }
  function onRect(r, tx, ty) {
    const cx = r.x + r.w / 2, cy = r.y + r.h / 2, dx = tx - cx, dy = ty - cy;
    const s = Math.min(Math.abs((r.w / 2) / (dx || 1e-9)), Math.abs((r.h / 2) / (dy || 1e-9)));
    return [cx + dx * s, cy + dy * s];
  }
  function text(g, x, y, str, o = {}) {
    const lines = String(str).split("\n");
    const lh = o.lh || 15;
    const t = el("text", { x, y: y - ((lines.length - 1) * lh) / 2, "text-anchor": o.anchor || "middle",
      "dominant-baseline": "middle", "font-size": o.size || 13, fill: o.fill || INK,
      "font-weight": o.weight || 400, "font-style": o.italic ? "italic" : "normal" }, g);
    lines.forEach((ln, i) => { const s = el("tspan", { x, dy: i ? lh : 0 }, t); s.textContent = ln; });
    return t;
  }

  function render(key, host) {
    const d = D[key];
    const svg = el("svg", { viewBox: `0 0 ${d.w} ${d.h}`, width: "100%", role: "img",
      "font-family": "Inter, 'Segoe UI', Arial, sans-serif" });
    el("title", {}, svg).textContent = d.title || "Actores de FraudGuard";
    const defs = el("defs", {}, svg);
    for (const [id, c] of [["arrInc", INC], ["arrExt", EXT]]) {
      const m = el("marker", { id: id + key, viewBox: "0 0 12 12", refX: 11, refY: 6, markerWidth: 11,
        markerHeight: 11, orient: "auto-start-reverse" }, defs);
      el("path", { d: "M1,1 L11,6 L1,11", fill: "none", stroke: c, "stroke-width": 1.6 }, m);
    }
    const mg = el("marker", { id: "gen" + key, viewBox: "0 0 16 16", refX: 15, refY: 8, markerWidth: 16,
      markerHeight: 16, orient: "auto", markerUnits: "userSpaceOnUse" }, defs);
    el("path", { d: "M1,1 L15,8 L1,15 Z", fill: "#fff", stroke: INK, "stroke-width": 1.4 }, mg);

    const gBox = el("g", {}, svg), gLinks = el("g", {}, svg), gNodes = el("g", {}, svg), gLab = el("g", {}, svg);
    if (d.box) {
      el("rect", { x: d.box.x, y: d.box.y, width: d.box.w, height: d.box.h, rx: 6, fill: "#fff",
        stroke: INK, "stroke-width": 1.5 }, gBox);
      text(gBox, d.box.x + 14, d.box.y + 18, d.title, { anchor: "start", weight: 700, size: 14 });
    }

    const nodes = {};
    for (const p of d.packages || []) {
      nodes[p.id] = { kind: "pkg", r: p };
      el("path", { d: `M${p.x},${p.y} h120 v-18 h-120 Z`, fill: FILL, stroke: INK, "stroke-width": 1.3 }, gNodes);
      el("rect", { x: p.x, y: p.y, width: p.w, height: p.h, fill: FILL, stroke: INK, "stroke-width": 1.3 }, gNodes);
      text(gNodes, p.x + 8, p.y - 9, "«subsistema»", { anchor: "start", size: 10, fill: MUTED });
      text(gNodes, p.x + 12, p.y + 18, p.name, { anchor: "start", weight: 700, size: 13.5 });
      const cols = p.cols || 1, per = Math.ceil(p.items.length / cols);
      p.items.forEach((it, i) => {
        const c = Math.floor(i / per), r = i % per;
        text(gNodes, p.x + 14 + c * (p.w / cols), p.y + 40 + r * 18.5, "○ " + it, { anchor: "start", size: 12 });
      });
    }
    for (const u of d.uc) {
      const rx = u.rx || d.rx || RX;
      nodes[u.id] = { kind: "uc", x: u.x, y: u.y, rx, ry: u.ry || RY };
      el("ellipse", { cx: u.x, cy: u.y, rx, ry: u.ry || RY, fill: FILL, stroke: INK,
        "stroke-width": 1.4 }, gNodes);
      const lines = u.l.split("\n").length;
      if (!u.noid) text(gNodes, u.x, u.y - (lines === 1 ? 9 : 15), u.id, { size: 10.5, fill: MUTED, weight: 600 });
      text(gNodes, u.x, u.y + (u.noid ? 0 : (lines === 1 ? 7 : 6)), u.l, { size: 13, lh: 14.5 });
    }
    for (const a of d.actors) {
      nodes[a.id] = { kind: "actor", x: a.x, y: a.y };
      const g = el("g", { stroke: INK, "stroke-width": 1.8, fill: "none" }, gNodes);
      const y = a.y;
      el("circle", { cx: a.x, cy: y - 40, r: 10, fill: "#fff" }, g);
      el("line", { x1: a.x, y1: y - 30, x2: a.x, y2: y - 2 }, g);
      el("line", { x1: a.x - 17, y1: y - 20, x2: a.x + 17, y2: y - 20 }, g);
      el("line", { x1: a.x, y1: y - 2, x2: a.x - 14, y2: y + 20 }, g);
      el("line", { x1: a.x, y1: y - 2, x2: a.x + 14, y2: y + 20 }, g);
      let ty = y + 36;
      const halo = t => { t.setAttribute("stroke", "#fff"); t.setAttribute("stroke-width", 5);
        t.setAttribute("paint-order", "stroke"); t.setAttribute("stroke-linejoin", "round"); };
      if (a.stereo) { halo(text(gLab, a.x, ty, `«${a.stereo}»`, { size: 10.5, fill: MUTED })); ty += 14; }
      const nl = a.name.split("\n").length;
      halo(text(gLab, a.x, ty + (nl - 1) * 7.5, a.name, { size: 13, weight: 600, italic: !!a.abstract }));
    }

    function anchor(n, tx, ty) {
      if (n.kind === "uc") return onEllipse(n.x, n.y, n.rx, n.ry, tx, ty);
      if (n.kind === "pkg") return onRect(n.r, tx, ty);
      return onEllipse(n.x, n.y - 10, 26, 46, tx, ty);
    }
    function center(n) { return n.kind === "pkg" ? [n.r.x + n.r.w / 2, n.r.y + n.r.h / 2] : [n.x, n.kind === "actor" ? n.y - 10 : n.y]; }

    for (const L of d.links) {
      const A = nodes[L.a], B = nodes[L.b];
      const [ax, ay] = center(A), [bx, by] = center(B);
      let [x1, y1] = anchor(A, bx, by), [x2, y2] = L.bp ? L.bp : anchor(B, ax, ay);
      if (L.t === "gen" && B.kind === "actor" && A.kind === "actor") {
        // del actor hijo a los pies/nombre del padre
        if (A.y > B.y) { x1 = A.x; y1 = A.y - 54; x2 = B.x; y2 = B.y + (B.stereo ? 62 : 54); }
      }
      const t = L.t || "assoc";
      const attrs = { x1, y1, x2, y2, stroke: INK, "stroke-width": 1.4 };
      if (t === "inc" || t === "ext") {
        attrs.stroke = t === "inc" ? INC : EXT; attrs["stroke-dasharray"] = "7 5";
        attrs["marker-end"] = `url(#${t === "inc" ? "arrInc" : "arrExt"}${key})`;
      }
      if (t === "gen") attrs["marker-end"] = `url(#gen${key})`;
      el("line", attrs, gLinks);
      if (t === "inc" || t === "ext") {
        const p = L.lp ?? 0.5, mx = x1 + (x2 - x1) * p, my = y1 + (y2 - y1) * p;
        const lab = t === "inc" ? "«include»" : "«extend»";
        const cond = L.c ? L.c.split("\n").map(s => `[${s}]`).join("\n") : "";
        const nl = 1 + (cond ? cond.split("\n").length : 0);
        const w = Math.max(70, ...(cond ? cond.split("\n") : [""]).map(s => s.length * 6.4 + 10));
        el("rect", { x: mx - w / 2, y: my - nl * 7.5 - 3, width: w, height: nl * 15 + 6, fill: "#fff", rx: 3 }, gLab);
        const col = t === "inc" ? INC : EXT;
        text(gLab, mx, my - (nl - 1) * 7.5, lab, { size: 11.5, fill: col, weight: 600 });
        if (cond) {
          const nc = nl - 1, y0 = my - (nl - 1) * 7.5;
          text(gLab, mx, y0 + 14 + ((nc - 1) * 13) / 2, cond, { size: 10.5, fill: col, italic: true, lh: 13 });
        }
      }
    }
    for (const n of d.notes || []) {
      el("path", { d: `M${n.x},${n.y} h${n.w - 14} l14,14 v${n.h - 14} h-${n.w} Z`, fill: "#fffbea",
        stroke: MUTED, "stroke-width": 1.1 }, gLab);
      text(gLab, n.x + 10, n.y + n.h / 2, n.text, { anchor: "start", size: 11, fill: INK, lh: 14 });
    }
    host.appendChild(svg);
  }

  window.renderCasosUso = function () {
    document.querySelectorAll(".diagram[data-d]").forEach(h => render(h.dataset.d, h));
  };
})();

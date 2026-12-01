"""Análisis previo de un dataset ANTES de entrenar (CRISP-DM: comprensión de los datos).

Automatiza las revisiones que evitan modelos engañosos:
  1. Columna objetivo: detecta candidatas binarias y valida la elegida.
  2. Fugas de etiqueta: columnas que por sí solas predicen la etiqueta casi perfectamente
     (p. ej., un ALERT_ID que sólo existe en los fraudes) o cuyo nombre lo sugiere.
  3. Identificadores: columnas numéricas que el sistema usaría como variable aunque sean IDs.
  4. Contadores de tiempo: variables que sólo crecen y hacen que el modelo «aprenda la fecha».
  5. Calidad: constantes, texto ignorado, nulos, duplicados, valores extremos.
  6. Desbalance de clases.
  7. Prueba rápida de modelos (opcional) sobre una muestra, con la importancia de variables y la detección
     de una variable dominante (artefacto probable del simulador o de la extracción).
  8. Recomendaciones: columnas a eliminar, preparación sugerida y modelos a entrenar en la aplicación.

Uso:  from fraudcore.precheck import analyze;  report = analyze(df, target=None, benchmark=True)
"""
from __future__ import annotations

import re
import time

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from sklearn.model_selection import train_test_split
from sklearn.tree import DecisionTreeClassifier

from .schema import EXCLUDED_COLUMNS

TARGET_NAMES = ["is_fraud", "isfraud", "tx_fraud", "fraud", "fraude", "es_fraude", "class", "label", "target",
                "is_sar", "sar", "y"]
ID_PAT = re.compile(r"(^id$|_id$|^id_|account|cuenta|^rut$|card|tarjeta|number|numero|uuid)", re.I)
LEAK_PAT = re.compile(r"(alert|scenario|escenario|^sar|_sar|label|etiqueta|chargeback|contracargo|resolu|reclamo|claim)", re.I)
TIME_PAT = re.compile(r"(time|timestamp|step|date|fecha|paso|^day|^dia)", re.I)
ENTITY_PAT = re.compile(r"(customer|cliente|account|cuenta|terminal|merchant|comercio|sender|receiver|emisor|receptor|card|tarjeta)", re.I)
DERIVED_BASE = {"log_amount": "Amount", "hour": "Time", "amount_rel_customer": "Amount"}

SEV_ORDER = {"crítico": 0, "advertencia": 1, "sugerencia": 2, "info": 3}


def _finding(col, sev, kind, msg, drop=False):
    return {"column": col, "severity": sev, "kind": kind, "message": msg, "drop": drop}


def _binary(s: pd.Series) -> bool:
    v = set(pd.unique(s.dropna()))
    return 1 < len(v) <= 2 and (v <= {0, 1, True, False, 0.0, 1.0} or v <= {"0", "1", "true", "false", "True", "False"})


def _to01(s: pd.Series) -> pd.Series:
    if s.dtype == object or str(s.dtype).startswith(("str", "string")):
        return s.astype(str).str.lower().map({"1": 1, "true": 1, "0": 0, "false": 0})
    return s.astype(float).astype("Int64")


def detect_target(df: pd.DataFrame) -> list[dict]:
    cands = []
    for c in df.columns:
        if not _binary(df[c]):
            continue
        y = _to01(df[c]).dropna()
        prev = float(y.mean())
        name_score = next((len(TARGET_NAMES) - i for i, n in enumerate(TARGET_NAMES) if c.lower() == n), 0)
        if not name_score and any(n in c.lower() for n in ("fraud", "fraude", "sar")):
            name_score = 5
        score = name_score * 10 + (5 if 0 < prev < 0.5 else 0)
        cands.append({"column": c, "positives": int(y.sum()), "prevalence": round(prev, 6), "score": score})
    return sorted(cands, key=lambda d: -d["score"])


def _single_feature_ap(x: pd.Series, y: np.ndarray, seed: int) -> float | None:
    """AUC-PR de un árbol pequeño entrenado sólo con esta columna (mide cuánto predice por sí sola)."""
    try:
        if x.dtype == object or str(x.dtype).startswith(("str", "string", "category")):
            if x.nunique() > 50:
                return None
            x = x.astype("category").cat.codes
        x = pd.to_numeric(x, errors="coerce")
        x = x.fillna(x.median() if x.notna().any() else 0).to_numpy().reshape(-1, 1)
        xa, xb, ya, yb = train_test_split(x, y, test_size=0.5, stratify=y, random_state=seed)
        tree = DecisionTreeClassifier(max_depth=3, min_samples_leaf=20, random_state=seed).fit(xa, ya)
        return float(average_precision_score(yb, tree.predict_proba(xb)[:, 1]))
    except Exception:
        return None


def analyze(df: pd.DataFrame, target: str | None = None, benchmark: bool = True, sample_rows: int = 200_000,
            seed: int = 42) -> dict:
    t0 = time.time()
    report: dict = {"rows": int(len(df)), "columns": int(df.shape[1]),
                    "memory_mb": round(float(df.memory_usage(deep=True).sum()) / 1e6, 1)}
    findings: list[dict] = []

    # 1. Objetivo -----------------------------------------------------------------------------------
    cands = detect_target(df)
    report["target_candidates"] = cands
    if target is None:
        target = cands[0]["column"] if cands else None
        report["target_source"] = "detectada" if target else None
    else:
        report["target_source"] = "indicada"
    report["target"] = target
    if not target or target not in df.columns:
        report["verdict"] = "no apto"
        report["verdict_reason"] = ("No se encontró una columna objetivo binaria (0/1, true/false)."
                                    if not target else f"La columna «{target}» no existe.")
        report["findings"], report["recommendations"] = findings, {}
        report["seconds"] = round(time.time() - t0, 1)
        return report
    if not _binary(df[target]):
        report["verdict"] = "no apto"
        report["verdict_reason"] = f"La columna «{target}» no es binaria."
        report["findings"], report["recommendations"] = findings, {}
        report["seconds"] = round(time.time() - t0, 1)
        return report

    y_full = _to01(df[target])
    labeled = y_full.notna()
    y_all = y_full[labeled].astype(int).to_numpy()
    n_pos = int(y_all.sum())
    prev = float(y_all.mean())
    report["balance"] = {"positives": n_pos, "negatives": int(len(y_all) - n_pos), "prevalence": round(prev, 6),
                         "unlabeled": int((~labeled).sum())}
    if n_pos < 10:
        findings.append(_finding(target, "crítico", "desbalance", f"Sólo {n_pos} casos positivos: se necesitan al "
                                 "menos 10 para separar entrenamiento, validación y prueba."))
    elif prev < 0.01:
        findings.append(_finding(target, "info", "desbalance", f"Prevalencia {prev*100:.3f} %: la exactitud es "
                                 "engañosa; evalúe con AUC-PR, recall y precisión, y use remuestreo híbrido."))
    if (~labeled).any():
        findings.append(_finding(target, "advertencia", "nulos", f"{int((~labeled).sum()):,} filas sin etiqueta: se "
                                 "descartarán al entrenar."))

    # Muestra estratificada para las pruebas por columna y la prueba de modelos
    work = df[labeled].copy()
    work[target] = y_all
    if len(work) > sample_rows:
        work, _ = train_test_split(work, train_size=sample_rows, stratify=work[target], random_state=seed)
    ys = work[target].to_numpy()
    report["sample_rows"] = int(len(work))

    # 2–5. Revisión por columna ----------------------------------------------------------------------
    columns = []
    order_index = np.arange(len(df))
    for c in df.columns:
        if c == target:
            continue
        s = df[c]
        info = {"column": c, "dtype": str(s.dtype), "nunique": int(s.nunique(dropna=True)),
                "nulls_pct": round(float(s.isna().mean()) * 100, 2)}
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        info["used_by_system"] = bool(numeric and c.lower() not in EXCLUDED_COLUMNS)
        ap = _single_feature_ap(work[c], ys, seed) if n_pos >= 10 and info["nunique"] > 1 else None
        info["single_ap"] = None if ap is None else round(ap, 4)
        columns.append(info)

        if info["nunique"] <= 1:
            findings.append(_finding(c, "info", "constante", "Valor constante: no aporta y se ignora."))
            continue
        if ap is not None and ap >= 0.98:
            findings.append(_finding(c, "crítico", "fuga", f"Predice la etiqueta casi perfectamente por sí sola "
                                     f"(AUC-PR {ap:.3f}). Probable fuga: un dato que sólo se conoce después del fraude "
                                     "o que se generó a partir de la etiqueta.", drop=True))
            continue
        if LEAK_PAT.search(c):
            findings.append(_finding(c, "advertencia", "fuga", "El nombre sugiere información posterior al hecho "
                                     "(alerta, escenario, resolución…). Confirme que existe al momento de la "
                                     "transacción.", drop=info["used_by_system"]))
        if not numeric:
            if ENTITY_PAT.search(c):
                findings.append(_finding(c, "sugerencia", "entidad", "Identificador de entidad en texto (se ignora). "
                                         "Úselo para calcular variables de comportamiento (frecuencia, monto promedio, "
                                         "riesgo) en ventanas de tiempo pasadas."))
            elif info["nunique"] <= 20:
                findings.append(_finding(c, "sugerencia", "texto", f"Categoría de texto con {info['nunique']} valores: "
                                         "se ignora. Si es relevante, codifíquela como columnas 0/1."))
            else:
                findings.append(_finding(c, "info", "texto", "Columna de texto: se ignora."))
            continue

        integer_like = pd.api.types.is_integer_dtype(s) or bool(np.all(np.mod(s.dropna().head(5000), 1) == 0))
        unique_ratio = info["nunique"] / max(len(df), 1)
        if c.lower() in EXCLUDED_COLUMNS:
            findings.append(_finding(c, "info", "identificador", "Identificador: el sistema ya lo excluye."))
        elif integer_like and info["nunique"] > 50 and (ID_PAT.search(c) or unique_ratio >= 0.98):
            findings.append(_finding(c, "advertencia", "identificador", "Parece un identificador numérico; el sistema "
                                     "lo usaría como variable y podría memorizar entidades.", drop=True))
            if ENTITY_PAT.search(c):
                findings.append(_finding(c, "sugerencia", "entidad", "Úselo para calcular variables de comportamiento "
                                         "por entidad en ventanas pasadas antes de eliminarlo."))
            continue

        is_time = bool(TIME_PAT.search(c))
        if info["nunique"] > 10:
            sv = s.to_numpy(dtype=float)
            ok = ~np.isnan(sv)
            if ok.sum() > 10:
                rho = pd.Series(sv[ok]).rank().corr(pd.Series(order_index[ok]).rank())
                if (is_time and abs(rho) >= 0.9) or abs(rho) >= 0.98:
                    findings.append(_finding(c, "advertencia", "tiempo", f"Contador que crece con el orden de las filas "
                                             f"(correlación {rho:.2f}). Como variable, el modelo aprendería la fecha y no "
                                             "generalizaría a períodos nuevos: use la hora del día o ventanas, y una "
                                             "partición temporal.", drop=False))
                    info["time_counter"] = True
            p99 = float(np.nanpercentile(sv, 99)) if ok.any() else 0
            mx = float(np.nanmax(sv)) if ok.any() else 0
            if p99 > 0 and mx > 100 * p99:
                findings.append(_finding(c, "advertencia", "extremos", f"Valores extremos: máximo {mx:,.2f} frente a "
                                         f"percentil 99 de {p99:,.2f}. Revise si son valores centinela o desbordes."))
        if info["nulls_pct"] > 30:
            findings.append(_finding(c, "advertencia", "nulos", f"{info['nulls_pct']} % de nulos: se imputarán con la "
                                     "mediana; considere eliminarla."))
        if ap is not None and 0.9 <= ap < 0.98:
            findings.append(_finding(c, "advertencia", "muy predictiva", f"Por sí sola alcanza AUC-PR {ap:.3f} "
                                     f"(azar = {prev:.4f}). Confirme que no es un artefacto de cómo se generaron los "
                                     "datos."))

    dup = int(df.duplicated().sum())
    if dup:
        findings.append(_finding(None, "info", "duplicados", f"{dup:,} filas duplicadas."))
    report["column_profile"] = columns

    drop = sorted({f["column"] for f in findings if f["drop"] and f["column"]})
    usable = [c["column"] for c in columns if c["used_by_system"] and c["column"] not in drop and c["nunique"] > 1]
    report["drop_columns"] = drop
    report["usable_features"] = usable
    if not usable:
        findings.append(_finding(None, "crítico", "variables", "Tras excluir columnas problemáticas no queda ninguna "
                                 "variable numérica utilizable."))

    # 7. Prueba rápida de modelos ----------------------------------------------------------------------
    bench = None
    if benchmark and usable and n_pos >= 10:
        bench = _benchmark(work[usable + [target]], target, prev, seed)
        report["benchmark"] = bench
        best = max(m["auc_pr"] for m in bench["models"])
        if best < max(1.5 * prev, prev + 0.02):
            findings.append(_finding(None, "advertencia", "sin señal", f"El mejor modelo de la prueba rápida alcanza "
                                     f"AUC-PR {best:.3f}, casi igual al azar ({prev:.3f}): las variables disponibles no "
                                     "distinguen los casos. Faltan datos de comportamiento (p. ej., las transacciones "
                                     "de cada cuenta)."))
        dom = bench.get("dominant")
        if dom:
            findings.append(_finding(dom["feature"], "advertencia", "dominante",
                                     f"Concentra el {dom['share']*100:.0f} % de la importancia del modelo. Sin «"
                                     f"{dom['base']}», el AUC-PR pasa de {dom['ap_with']:.3f} a {dom['ap_without']:.3f}: "
                                     "verifique que no sea un artefacto y presente ambas variantes."))

    findings.sort(key=lambda f: (SEV_ORDER[f["severity"]], f["column"] or ""))
    report["findings"] = findings
    report["recommendations"] = _recommend(report, prev, bench)
    n_crit = sum(f["severity"] == "crítico" for f in findings)
    n_warn = sum(f["severity"] == "advertencia" for f in findings)
    if n_crit:
        report["verdict"] = "no apto"
        report["verdict_reason"] = (f"{n_crit} problema(s) crítico(s). Elimine las columnas marcadas antes de entrenar "
                                    "(puede crear una versión limpia desde esta página).")
    elif n_warn:
        report["verdict"] = "apto con advertencias"
        report["verdict_reason"] = f"{n_warn} advertencia(s) por revisar."
    else:
        report["verdict"] = "apto"
        report["verdict_reason"] = "No se encontraron problemas relevantes."
    report["seconds"] = round(time.time() - t0, 1)
    return report


def _benchmark(df: pd.DataFrame, target: str, prev: float, seed: int) -> dict:
    from .training import TrainConfig, train

    rs = "smote_under" if prev < 0.05 else "none"
    xgb = {"n_estimators": 150, "max_depth": 6, "learning_rate": 0.1}
    models = []

    def run(name, algorithm, params, resampling, data):
        t = time.time()
        r = train(data, TrainConfig(algorithm=algorithm, params=params, resampling=resampling, target=target, seed=seed))
        m = r["report"]["metrics"]["test"]
        imp = r["report"]["global_importance"]
        tot = sum(i["mean_abs_shap"] for i in imp) or 1
        return {"name": name, "algorithm": algorithm, "resampling": resampling, "auc_pr": round(m["auc_pr"], 4),
                "precision": round(m["precision"], 4), "recall": round(m["recall"], 4), "mcc": round(m["mcc"], 4),
                "seconds": round(time.time() - t, 1),
                "importance": [{"feature": i["feature"], "share": round(i["mean_abs_shap"] / tot, 3)} for i in imp[:8]]}

    models.append(run("Regresión logística (línea base)", "logistic_regression", {"class_weight": "balanced"}, "none", df))
    xg = run(f"XGBoost ({'híbrido' if rs != 'none' else 'sin remuestreo'})", "xgboost",
             xgb | ({"scale_pos_weight": 1} if rs != "none" else {}), rs, df)
    models.append(xg)
    out = {"rows": int(len(df)), "models": models, "baseline_ap": round(prev, 6), "dominant": None,
           "nonlinear_gap": round(xg["auc_pr"] - models[0]["auc_pr"], 4)}
    if xg["importance"] and xg["importance"][0]["share"] >= 0.45 and len(df.columns) - 1 >= 3:
        top = xg["importance"][0]["feature"]
        base = DERIVED_BASE.get(top, top)
        if base in df.columns and len(df.columns) > 2:
            wo = run(f"XGBoost sin «{base}»", "xgboost", xgb | ({"scale_pos_weight": 1} if rs != "none" else {}), rs,
                     df.drop(columns=[base]))
            models.append(wo)
            out["dominant"] = {"feature": top, "base": base, "share": xg["importance"][0]["share"],
                               "ap_with": xg["auc_pr"], "ap_without": wo["auc_pr"]}
    return out


def _recommend(report: dict, prev: float, bench: dict | None) -> dict:
    rows = report["rows"]
    rs = "smote_under" if prev < 0.05 else "none"
    xgb_ap = None
    if bench:
        xgb_ap = next((m["auc_pr"] for m in bench["models"] if m["algorithm"] == "xgboost"), None)
    strong = xgb_ap is not None and xgb_ap >= 0.7
    xgb_params = {"n_estimators": 400, "max_depth": 6, "learning_rate": 0.05}
    hyb = xgb_params | ({"scale_pos_weight": 1} if rs != "none" else {})
    models = [
        {"name": "xgb-hibrido-recall85" if rs != "none" else "xgb-recall85", "algorithm": "xgboost", "params": hyb,
         "resampling": rs, "threshold_strategy": "recall" if strong else "f1", "target_recall": 0.85,
         "role": "Candidato a producción",
         "reason": ("Buen desempeño en la prueba rápida: el umbral por recall ≥ 0,85 debería costar pocas alertas falsas."
                    if strong else "Desempeño moderado en la prueba rápida: empiece con umbral por F1 y evalúe subir el recall.")},
        {"name": "xgb-hibrido" if rs != "none" else "xgb", "algorithm": "xgboost", "params": hyb, "resampling": rs,
         "threshold_strategy": "f1", "role": "Comparación", "reason": "Mismo modelo con umbral por F1 (menos alertas)."},
        {"name": "xgb-pesos", "algorithm": "xgboost", "params": xgb_params | {"scale_pos_weight": 0}, "resampling": "none",
         "threshold_strategy": "f1", "role": "Comparación", "reason": "Compara remuestreo frente a pesos de clase."},
        {"name": "rf", "algorithm": "random_forest", "params": {"n_estimators": 150, "max_depth": 16, "min_samples_leaf": 5},
         "resampling": "none", "threshold_strategy": "f1", "role": "Comparación",
         "reason": "Segundo algoritmo de árboles" + (" (varios minutos con este tamaño)." if rows > 500_000 else ".")},
        {"name": "logreg", "algorithm": "logistic_regression", "params": {"class_weight": "balanced"},
         "resampling": "none", "threshold_strategy": "f1", "role": "Línea base",
         "reason": "Modelo interpretable de referencia" + (
             "; en la prueba rápida quedó muy por debajo de XGBoost (relaciones no lineales)."
             if bench and bench["nonlinear_gap"] > 0.2 else ".")},
    ]
    if not strong:
        # Sin desempeño suficiente para fijar recall ≥ 0,85: el candidato usa umbral por F1 y se evita la fila repetida
        models[0] = models[1] | {"role": "Candidato a producción",
                                 "reason": "Desempeño moderado en la prueba rápida: umbral por F1; evalúe subir el "
                                           "recall después del entrenamiento completo."}
        models.pop(1)
    not_recommended = [
        {"algorithm": "isolation_forest", "reason": "Detecta anomalías sin etiqueta; con etiquetas disponibles suele "
                                                    "rendir mucho menos que los modelos supervisados."}]
    if rows > 300_000:
        not_recommended.append({"algorithm": "mlp", "reason": "Lento con este tamaño y sin ventaja esperada sobre XGBoost."})

    prep = []
    kinds = {(f["kind"], f["column"]) for f in report["findings"]}
    if any(k == "entidad" for k, _ in kinds):
        prep.append("Calcule variables de comportamiento por entidad (cliente, cuenta, terminal) usando sólo ventanas "
                    "pasadas, como scripts/prepare_handbook.py o scripts/prepare_amlsim.py.")
    if any(k == "tiempo" for k, _ in kinds):
        prep.append("Reemplace el contador de tiempo por la hora del día o el día de la semana y separe por tiempo: "
                    "entrene con el período inicial y puntúe los períodos posteriores como lotes.")
    if bench and bench.get("dominant"):
        prep.append(f"Entrene también una variante sin «{bench['dominant']['base']}» para separar lo que aporta el "
                    "comportamiento de lo que aporta esa variable.")
    if report["drop_columns"]:
        prep.append("Elimine antes de entrenar: " + ", ".join(report["drop_columns"]) + ".")
    no_signal = any(f["kind"] == "sin señal" for f in report["findings"])
    leak = any(f["severity"] == "crítico" for f in report["findings"])
    if leak:
        advice = ("Primero elimine las columnas críticas (cree la versión limpia); luego entrene el candidato a "
                  "producción y las comparaciones.")
    elif no_signal:
        advice = ("No conviene entrenar todavía: las variables no distinguen los casos. Prepare variables de "
                  "comportamiento y vuelva a analizar.")
    elif strong:
        advice = (f"Entrene primero «{models[0]['name']}» (XGBoost{' con remuestreo híbrido' if rs != 'none' else ''} y "
                  "umbral por recall ≥ 0,85): es el candidato a producción. Las demás definiciones sirven para comparar.")
    else:
        advice = (f"Entrene «{models[0]['name']}» (candidato) y las comparaciones; con el desempeño de la prueba rápida, "
                  "fijar el recall en 0,85 generaría muchas alertas falsas.")
    return {"models": models, "not_recommended": not_recommended, "preparation": prep,
            "target_column": report["target"], "advice": advice, "train_now": not (leak or no_signal)}

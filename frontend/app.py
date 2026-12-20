"""FraudGuard · Front (Flask). Tablero para analistas, jefe de riesgo y auditoría (M5, RF-06, RNF-08).

Uso: python -m frontend.app   (http://127.0.0.1:5000)
"""
from __future__ import annotations

import json
import os
import secrets
from datetime import datetime
from functools import wraps
from pathlib import Path

from flask import Flask, flash, redirect, render_template, request, session, url_for

from . import api_client as api
from .api_client import ApiError

app = Flask(__name__)
_key_file = Path(__file__).resolve().parents[1] / "data" / ".flask_secret"
_key_file.parent.mkdir(parents=True, exist_ok=True)
if not _key_file.exists():
    _key_file.write_text(secrets.token_hex(32), encoding="utf-8")
app.secret_key = os.getenv("FG_FLASK_SECRET", _key_file.read_text(encoding="utf-8").strip())
app.config.update(MAX_CONTENT_LENGTH=1024 * 1024 * 1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

STATUS_LABELS = {"pendiente": "Pendiente", "en_revision": "En revisión", "fraude_confirmado": "Fraude confirmado",
                 "falso_positivo": "Falso positivo", "queued": "En cola", "running": "Entrenando",
                 "done": "Completado", "failed": "Falló", "estable": "Estable", "advertencia": "Advertencia",
                 "critico": "Crítico"}
ROLE_LABELS = {"admin": "Administrador", "jefe_riesgo": "Jefe de riesgo", "analista": "Analista", "auditor": "Auditor"}


@app.template_filter("pct")
def pct(v, digits=1):
    return "—" if v is None else f"{v * 100:.{digits}f} %".replace(".", ",")


@app.template_filter("num")
def num(v, digits=3):
    if v is None:
        return "—"
    if isinstance(v, int):
        return f"{v:,}".replace(",", ".")
    return f"{v:.{digits}f}".replace(".", ",")


@app.template_filter("dt")
def dt(v):
    if not v:
        return "—"
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if d.tzinfo is None:  # la API entrega UTC
            from datetime import timezone
            d = d.replace(tzinfo=timezone.utc)
        return d.astimezone().strftime("%d-%m-%Y %H:%M")  # hora local del servidor
    except ValueError:
        return str(v)


@app.template_filter("tojson_pretty")
def tojson_pretty(v):
    return json.dumps(v, indent=2, ensure_ascii=False, default=str)


@app.context_processor
def inject():
    return {"me": session.get("user"), "STATUS": STATUS_LABELS, "ROLES": ROLE_LABELS}


def login_required(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not session.get("token"):
            return redirect(url_for("login", next=request.path))
        try:
            return f(*a, **kw)
        except ApiError as e:
            if e.status == 401:
                session.clear()
                flash("La sesión expiró. Ingrese nuevamente.", "warning")
                return redirect(url_for("login"))
            flash(e.detail, "danger")
            return redirect(request.referrer or url_for("dashboard"))
    return wrapper


# ---------------------------------------------------------------- autenticación
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        try:
            r = api.post("/auth/login", json={"email": request.form["email"], "password": request.form["password"],
                                              "totp": request.form.get("totp") or None})
            session.clear()
            session["token"], session["user"] = r["access_token"], r["user"]
            return redirect(request.args.get("next") or url_for("dashboard"))
        except ApiError as e:
            flash(e.detail, "danger")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/account", methods=["GET", "POST"])
@login_required
def account():
    setup = None
    if request.method == "POST":
        if request.form.get("action") == "setup":
            setup = api.post("/auth/totp/setup", params={"code": request.form.get("current_code") or None})
        else:
            api.post("/auth/totp/enable", params={"code": request.form["code"]})
            session["user"] = api.get("/auth/me")
            flash("Segundo factor activado.", "success")
            return redirect(url_for("account"))
    return render_template("account.html", setup=setup)


# ---------------------------------------------------------------- tablero
@app.route("/")
@login_required
def dashboard():
    ov = api.get("/metrics/overview")
    alerts = api.get("/alerts", params={"status": "pendiente", "limit": 8})
    return render_template("dashboard.html", ov=ov, alerts=alerts)


# ---------------------------------------------------------------- datasets
@app.route("/datasets", methods=["GET", "POST"])
@login_required
def datasets():
    if request.method == "POST":
        f = request.files.get("file")
        if not f or not f.filename:
            flash("Seleccione un archivo CSV.", "warning")
        else:
            d = api.post("/datasets", files={"file": (f.filename, f.stream, "text/csv")},
                         data={"name": request.form.get("name", ""),
                               "target_column": request.form.get("target_column", "Class")})
            flash(f"Dataset «{d['name']}» cargado: {d['rows']:,} filas, {d['n_fraud']:,} fraudes.", "success")
            return redirect(url_for("dataset_detail", dataset_id=d["id"]))
    return render_template("datasets.html", datasets=api.get("/datasets"))


@app.route("/datasets/<int:dataset_id>")
@login_required
def dataset_detail(dataset_id):
    return render_template("dataset_detail.html", ds=api.get(f"/datasets/{dataset_id}"),
                           configs=api.get("/model-configs"))


@app.post("/datasets/<int:dataset_id>/augment")
@login_required
def dataset_augment(dataset_id):
    d = api.post(f"/datasets/{dataset_id}/augment-with-feedback")
    flash(f"Nuevo dataset con retroalimentación: {d['rows']:,} filas.", "success")
    return redirect(url_for("dataset_detail", dataset_id=d["id"]))


# ---------------------------------------------------------------- análisis previo
ALGO_LABELS = {"xgboost": "XGBoost", "random_forest": "Random Forest", "logistic_regression": "Regresión logística",
               "isolation_forest": "Isolation Forest", "mlp": "Red neuronal (MLP)", "decision_tree": "Árbol de decisión"}
RS_LABELS = {"none": "Sin remuestreo", "smote": "SMOTE", "undersample": "Submuestreo", "smote_under": "Híbrido (SMOTE + submuestreo)",
             "smote_tomek": "SMOTE + Tomek"}


def _slug(text: str) -> str:
    import re
    return re.sub(r"[^a-z0-9]+", "-", (text or "dataset").lower()).strip("-")[:20] or "dataset"


@app.route("/datasets/analyze", methods=["GET", "POST"])
@login_required
def dataset_analyze():
    if request.method == "POST":
        f = request.files.get("file")
        if not f or not f.filename:
            flash("Seleccione un archivo CSV.", "warning")
            return redirect(url_for("dataset_analyze"))
        report = api.post("/datasets/analyze", files={"file": (f.filename, f.stream, "text/csv")},
                          data={"target_column": request.form.get("target_column", ""),
                                "benchmark": "true" if request.form.get("benchmark") else "false"}, timeout=1800)
        return render_template("dataset_analysis.html", r=report, mode="upload", prefix=_slug(f.filename.rsplit(".", 1)[0]),
                               ALGO=ALGO_LABELS, RS=RS_LABELS)
    return render_template("dataset_analyze.html")


@app.route("/datasets/<int:dataset_id>/analysis")
@login_required
def dataset_analysis(dataset_id):
    report = api.get(f"/datasets/{dataset_id}/analysis", timeout=1800)
    return render_template("dataset_analysis.html", r=report, mode="dataset", prefix=_slug(report.get("filename")),
                           ALGO=ALGO_LABELS, RS=RS_LABELS)


@app.post("/datasets/analysis/apply")
@login_required
def dataset_analysis_apply():
    """Crea (si corresponde) el dataset limpio y las definiciones de modelo elegidas, y encola su entrenamiento."""
    target = request.form["target_column"]
    if request.form.get("token"):
        d = api.post("/datasets/from-analysis", json={"token": request.form["token"], "name": request.form.get("name", ""),
                                                      "target_column": target,
                                                      "drop_columns": request.form.getlist("drop")}, timeout=1800)
        dataset_id = d["id"]
        flash(f"Dataset «{d['name']}» creado: {d['rows']:,} filas, {d['n_fraud']:,} casos positivos"
              + (f"; columnas eliminadas: {', '.join(request.form.getlist('drop'))}." if request.form.getlist("drop") else "."),
              "success")
    else:
        dataset_id = int(request.form["dataset_id"])
    prefix = _slug(request.form.get("prefix") or "modelo")
    jobs = []
    for i in request.form.getlist("models"):
        rec = json.loads(request.form[f"rec_{i}"])
        cfg = {"name": f"{prefix}-{rec['name']}", "algorithm": rec["algorithm"], "params": rec["params"],
               "resampling": rec["resampling"], "threshold_strategy": rec["threshold_strategy"],
               "target_recall": rec.get("target_recall", 0.85), "seed": 42}
        c = api.post("/model-configs", json=cfg)
        jobs.append(api.post("/training-jobs", json={"dataset_id": dataset_id, "config_id": c["id"]})["id"])
    if jobs:
        flash(f"{len(jobs)} entrenamiento(s) en cola: " + ", ".join(f"#{j}" for j in jobs) + ".", "info")
        return redirect(url_for("jobs"))
    return redirect(url_for("dataset_detail", dataset_id=dataset_id))


# ---------------------------------------------------------------- core de modelos
@app.route("/models/configs", methods=["GET", "POST"])
@login_required
def model_configs():
    catalog = api.get("/models/catalog")
    if request.method == "POST":
        alg = request.form["algorithm"]
        params = {k.split("__", 1)[1]: v for k, v in request.form.items() if k.startswith(f"p_{alg}__")}
        c = api.post("/model-configs", json={
            "name": request.form["name"], "algorithm": alg, "params": params,
            "resampling": request.form["resampling"], "seed": int(request.form.get("seed") or 42),
            "test_size": float(request.form.get("test_size") or 0.2), "val_size": float(request.form.get("val_size") or 0.2),
            "threshold_strategy": request.form.get("threshold_strategy", "f1"),
            "target_recall": float(request.form.get("target_recall") or 0.85)})
        flash(f"Modelo «{c['name']}» definido.", "success")
        ds_id = request.form.get("dataset_id")
        if ds_id:
            j = api.post("/training-jobs", json={"dataset_id": int(ds_id), "config_id": c["id"]})
            flash(f"Entrenamiento #{j['id']} en cola.", "info")
            return redirect(url_for("job_detail", job_id=j["id"]))
        return redirect(url_for("model_configs"))
    return render_template("model_configs.html", catalog=catalog, configs=api.get("/model-configs"),
                           datasets=api.get("/datasets"))


@app.post("/train")
@login_required
def train():
    j = api.post("/training-jobs", json={"dataset_id": int(request.form["dataset_id"]),
                                         "config_id": int(request.form["config_id"])})
    flash(f"Entrenamiento #{j['id']} en cola.", "info")
    return redirect(url_for("job_detail", job_id=j["id"]))


@app.route("/jobs")
@login_required
def jobs():
    data = api.get("/training-jobs")
    if request.headers.get("HX-Request"):
        return render_template("_jobs_table.html", jobs=data)
    return render_template("jobs.html", jobs=data)


@app.route("/jobs/<int:job_id>")
@login_required
def job_detail(job_id):
    job = api.get(f"/training-jobs/{job_id}")
    if request.headers.get("HX-Request"):
        # HTTP 286 indica a HTMX que detenga el sondeo cuando el trabajo terminó
        return render_template("_job_status.html", job=job), (286 if job["status"] in ("done", "failed") else 200)
    return render_template("job_detail.html", job=job)


@app.route("/models")
@login_required
def models():
    return render_template("models.html", models=api.get("/trained-models"))


@app.route("/models/<int:model_id>")
@login_required
def model_detail(model_id):
    return render_template("model_detail.html", m=api.get(f"/trained-models/{model_id}"))


@app.post("/models/<int:model_id>/promote")
@login_required
def model_promote(model_id):
    m = api.post(f"/trained-models/{model_id}/promote",
                 json={"force": bool(request.form.get("force")), "reason": request.form.get("reason", "")})
    flash(f"Modelo {m['version']} promovido a producción.", "success")
    return redirect(url_for("model_detail", model_id=model_id))


# ---------------------------------------------------------------- puntuación
@app.route("/score", methods=["GET", "POST"])
@login_required
def score():
    result = batch = None
    sample = request.args.get("sample")
    tx_json = ""
    if sample:
        # El ejemplo sale del dataset con que se entrenó el modelo en producción (mismas columnas);
        # si no hay modelo activo, del dataset más reciente.
        active = next((m for m in api.get("/trained-models") if m.get("is_active")), None)
        ds_id = active["dataset_id"] if active else next((d["id"] for d in api.get("/datasets")), None)
        if ds_id:
            s = api.get(f"/datasets/{ds_id}/sample", params={"n": 1, "fraud_only": sample == "fraud"})
            tx_json = json.dumps(s["rows"][0], indent=2)
    if request.method == "POST":
        if request.form.get("mode") == "single":
            tx_json = request.form["tx"]
            try:
                feats = json.loads(tx_json)
            except json.JSONDecodeError as e:
                flash(f"JSON inválido: {e}", "danger")
                return render_template("score.html", tx_json=tx_json, result=None, batch=None)
            result = api.post("/score", json={"features": feats, "external_id": request.form.get("external_id") or None})
        else:
            f = request.files.get("file")
            if not f or not f.filename:
                flash("Seleccione un archivo CSV.", "warning")
            else:
                batch = api.post("/score/batch", files={"file": (f.filename, f.stream, "text/csv")},
                                 data={"name": request.form.get("name", ""),
                                       "target_column": request.form.get("target_column", "Class")})
    return render_template("score.html", tx_json=tx_json, result=result, batch=batch)


# ---------------------------------------------------------------- alertas
@app.route("/alerts")
@login_required
def alerts():
    page = int(request.args.get("page", 1))
    params = {k: v for k, v in {"status": request.args.get("status", "pendiente"), "level": request.args.get("level"),
                                "min_prob": request.args.get("min_prob"), "batch_id": request.args.get("batch_id"),
                                "limit": 50, "offset": (page - 1) * 50}.items() if v not in (None, "")}
    if params.get("status") == "todas":
        params.pop("status")
    return render_template("alerts.html", data=api.get("/alerts", params=params), page=page, args=request.args)


@app.route("/alerts/<int:alert_id>", methods=["GET", "POST"])
@login_required
def alert_detail(alert_id):
    if request.method == "POST":
        api.post(f"/alerts/{alert_id}/resolve", json={"status": request.form["status"],
                                                      "notes": request.form.get("notes", "")})
        flash("Resolución registrada en la bitácora.", "success")
        nxt = api.get("/alerts", params={"status": "pendiente", "limit": 1})
        if request.form.get("next") and nxt["items"]:
            return redirect(url_for("alert_detail", alert_id=nxt["items"][0]["id"]))
        return redirect(url_for("alerts"))
    return render_template("alert_detail.html", a=api.get(f"/alerts/{alert_id}"))


# ---------------------------------------------------------------- monitoreo
@app.route("/drift")
@login_required
def drift():
    return render_template("drift.html", reports=api.get("/drift-reports"), batches=api.get("/batches"))


@app.route("/drift/<int:report_id>")
@login_required
def drift_detail(report_id):
    return render_template("drift_detail.html", d=api.get(f"/drift-reports/{report_id}"))


@app.route("/audit")
@login_required
def audit():
    page = int(request.args.get("page", 1))
    params = {"limit": 50, "offset": (page - 1) * 50}
    if request.args.get("action"):
        params["action"] = request.args["action"]
    verify = api.get("/audit/verify") if request.args.get("verify") else None
    return render_template("audit.html", data=api.get("/audit", params=params), page=page, verify=verify)


@app.route("/users", methods=["GET", "POST"])
@login_required
def users():
    if request.method == "POST":
        if request.form.get("toggle"):
            api.post(f"/users/{request.form['toggle']}/toggle")
        else:
            api.post("/users", json={k: request.form[k] for k in ("email", "full_name", "password", "role")})
            flash("Usuario creado.", "success")
        return redirect(url_for("users"))
    return render_template("users.html", users=api.get("/users"))


@app.route("/favicon.ico")
def favicon():
    """Los navegadores piden /favicon.ico en la raíz aunque la página indique otro ícono."""
    return app.send_static_file("favicon.ico")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("FG_FRONT_PORT", "5000")), debug=os.getenv("FG_DEBUG") == "1")

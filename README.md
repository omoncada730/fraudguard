# FraudGuard — Detección de fraude bancario con ML e IA explicable

Prototipo del anteproyecto *"Sistema inteligente de detección de fraude bancario en transacciones electrónicas
mediante aprendizaje automático e inteligencia artificial explicable"* (UNAB · ACIF3001 · O. Moncada).

| Capa | Tecnología | Carpeta |
|---|---|---|
| Front (tablero, carga de datasets, alertas) | Flask + Jinja2 + Bootstrap + HTMX + Chart.js | `frontend/` |
| Backend (API REST, OpenAPI en `/docs`) | FastAPI + SQLAlchemy | `backend/app/` |
| Core ML (definición y entrenamiento de modelos) | scikit-learn, XGBoost, imbalanced-learn, SHAP | `fraudcore/` |
| Worker de entrenamiento | Proceso Python que consume la cola en BD | `backend/app/worker.py` |
| Base de datos | SQLite (modo WAL); migrable a PostgreSQL con `FG_DATABASE_URL` | `data/fraudguard.db` |

## Puesta en marcha (Windows, Python 3.11+)

**Forma rápida:** doble clic en el acceso directo **FraudGuard** del escritorio (ícono de escudo) o en
`iniciar_fraudguard.bat`. La primera vez crea el entorno e instala las dependencias; luego cierra instancias anteriores
de FraudGuard (sin tocar otros procesos de Python), levanta API (8010), worker y front (5000) y abre el navegador
(`set FG_NO_BROWSER=1` lo evita). Ctrl + C detiene todo.

Para crear el acceso directo en el escritorio (PowerShell):
```powershell
$r='C:\Anteproyecto\Desarrollo\fraudguard'
$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\FraudGuard.lnk')
$s.TargetPath="$r\iniciar_fraudguard.bat"; $s.WorkingDirectory=$r
$s.IconLocation="$r\frontend\static\favicon.ico,0"; $s.Save()
```

**Forma manual:**

```powershell
cd C:\Anteproyecto\Desarrollo\fraudguard
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python scripts\make_sample.py          # dataset sintético de prueba (opcional)
.\.venv\Scripts\python run_all.py                      # API :8010 + worker + front :5000
```

- Front: http://127.0.0.1:5000 — credenciales del administrador en `data\credenciales_admin.txt` (no versionado).
  En una instalación nueva el usuario inicial se toma de `FG_ADMIN_EMAIL` / `FG_ADMIN_PASSWORD` (`.env`).
- API y documentación OpenAPI: http://127.0.0.1:8010/docs
- Componentes por separado: `python -m uvicorn backend.app.main:app --port 8010`, `python -m backend.app.worker`,
  `python -m frontend.app`.
- **Puertos:** la API usa el **8010** (antes 8000, cambiado para no chocar con otros servicios locales) y el front
  el 5000. Se cambian con `FG_API_PORT` / `FG_FRONT_PORT`; los scripts que llaman a la API usan `FG_API_URL` o `--api`.
- **Ícono:** `frontend/static/icon.svg` (escudo azul, check y punto naranja de alerta); `scripts/make_icons.py`
  genera `favicon.ico` y los PNG. Se usa en la pestaña del navegador, la barra superior, el ingreso y el acceso directo.

**Dataset real:** `creditcard.csv` (Worldline & ML Group–ULB, 284.807 transacciones). Fuente oficial: Kaggle
`mlg-ulb/creditcardfraud` (requiere sesión). Se usó el espejo público de TensorFlow
`https://storage.googleapis.com/download.tensorflow.org/data/creditcard.csv`, verificado: 284.807 filas, 492 fraudes,
SHA-256 `76274b691b16a6c49d3f159c883398e03ccd6d1ee12d9d8ee38f4b4b98551a89`. Guárdelo en `data/real/` y ejecute
`python scripts/train_real.py` con la app corriendo (carga el dataset y entrena la batería de modelos).

**Dataset grande (modelo en producción):** simulador del *Fraud Detection Handbook* (Le Borgne, Siblini, Lebichot y Bontempi,
2022; ULB y Worldline), 1.754.155 transacciones, 14.681 fraudes, 4.990 clientes, 10.000 terminales, 183 días de 2018.
Público en `github.com/Fraud-Detection-Handbook/simulated-data-raw` (sin licencia declarada; citar el libro).
```powershell
git clone --depth 1 https://github.com/Fraud-Detection-Handbook/simulated-data-raw.git data\handbook\raw_repo
.\.venv\Scripts\python -I scripts\scan_pickles.py data\handbook\raw_repo\data   # verifica los .pkl SIN ejecutarlos
.\.venv\Scripts\python -I scripts\prepare_handbook.py                            # variables causales + partición temporal
.\.venv\Scripts\python scripts\train_real.py --csv data\handbook\handbook_train.csv --name "Handbook" --prefix hb2
.\.venv\Scripts\python -I scripts\prepare_handbook.py --delay 1                  # variante de 1 día (en producción)
.\.venv\Scripts\python scripts\train_real.py --csv data\handbook\handbook_d1_train.csv --name "Handbook 1 día" --prefix hb2-d1 --quick
```
`prepare_handbook.py` calcula, sólo con información pasada, el comportamiento del cliente (nº de transacciones y monto
promedio en 1, 7 y 30 días) y el riesgo del terminal (proporción de fraudes en 1, 7 y 30 días con 7 días de retraso de
etiqueta, configurable con `--delay`); usa la hora del día (no un contador absoluto); descarta 37 días de
calentamiento; y separa
`handbook_train.csv` (8 may–31 jul) de los lotes posteriores `handbook_lote_2018-08.csv` y `handbook_lote_2018-09.csv`.

## Documentación

Todo está en `docs/`:

| Documento | Para quién | Contenido |
|---|---|---|
| `Manual_Usuario_FraudGuard.pdf` | Analistas y jefes de riesgo | Uso de cada pantalla e interpretación de resultados; Anexo A: guía para evaluar una sola transacción |
| `Manual_Tecnico_FraudGuard.pdf` | Área técnica | Arquitectura, instalación, API, core de ML y metodología |
| `Modelos_y_Glosario_FraudGuard.pdf` | Todos | Los seis modelos (cómo funcionan, fortalezas, resultados), remuestreo, umbral y glosario de términos: recall, precisión, AUC-PR, MCC, desbalance, deriva, PSI, SHAP, fuga de etiqueta… |
| `Guia_Evaluar_Transaccion_FraudGuard.pdf` | Analistas | Cómo evaluar una sola transacción (JSON suelto, CSV de una fila o API), diagrama del proceso, resultado esperado y problemas frecuentes. Usa los archivos de prueba `data/samples/transaccion_prueba_fraude.json` y `.csv` (fraude real del lote Handbook de agosto 2018). También como Anexo A del manual de usuario |
| `Modelo_Procesos_FraudGuard.pdf` | Todos | Modelo de procesos en 11 procesos (P1 acceso … P11 auditoría): actores, entradas, salidas, reglas, endpoints y un diagrama por proceso. También en la sección 3.3 del manual técnico |
| `Casos_de_Uso_FraudGuard.pdf` | Todos | Modelo de casos de uso UML (vista +1 del modelo 4+1): 7 actores con su jerarquía de roles, diagrama general por subsistemas, 5 diagramas detallados con «include»/«extend», tablas CU-01…CU-34 con endpoint y requisito, especificación de los casos principales y trazabilidad a RF-01…RF-10. Fuentes en `docs/casos_uso_fuentes/` |
| `Modelo_4mas1_FraudGuard.pdf` | Arquitectura / desarrollo | Modelo de vistas 4+1: vista lógica (diagrama de clases y estados de Alerta, Trabajo y Modelo), de procesos (procesos en ejecución, concurrencia y secuencias de puntuación y entrenamiento), de desarrollo (componentes y reglas de dependencia), física (despliegue actual y propuesto) y validación con el CU-21. También en la sección 3.5 del manual técnico. Fuentes en `docs/modelo_4mas1_fuentes/` |

La fuente del modelo de procesos es `docs/procesos_fuentes/modelo_procesos.html` (diagramas mermaid); `render_procesos.js` genera el PDF y las
imágenes de `docs/img/procesos/` con Chrome (`node render_procesos.js <html> <pdf> <carpeta_img>`, requiere `puppeteer-core`).

## Flujo de uso
0. **Datasets → Analizar antes de cargar** (recomendado) → informe de calidad y modelos sugeridos; puede crear
   la versión limpia y encolar los entrenamientos en un paso (ver *Análisis previo del dataset*).
1. **Datasets** → cargar CSV (se valida el esquema y se perfila el desbalance).
2. **Modelos → Definir y entrenar** → elegir algoritmo, hiperparámetros, remuestreo, criterio de umbral y semilla.
3. **Entrenamientos** → progreso en vivo; el worker hace partición estratificada 60/20/20, remuestreo *sólo* en entrenamiento, umbral en validación y métricas en prueba intacta.
4. **Comparar y promover** → precisión, recall, F1, AUC-PR, MCC; sólo se promueve si recall ≥ 0,85 y AUC-PR ≥ 0,80 (un admin puede forzar con justificación auditada).
5. **Puntuar** → transacción en línea (JSON) o lote CSV; las que superan el umbral generan alertas con explicación SHAP.
6. **Alertas** → cola priorizada; el analista confirma fraude / falso positivo (queda como etiqueta para reentrenar).
7. **Deriva** → por cada lote ≥ 50 filas: PSI/KS por variable, patrón de transacciones de alto riesgo y caída de recall si hay etiquetas.
8. **Auditoría** → bitácora inmutable (triggers SQLite + cadena de hash SHA-256) con verificación de integridad.

## Análisis previo del dataset

Módulo `fraudcore/precheck.py` (fase de *comprensión de los datos* de CRISP-DM). Revisa un CSV **antes** de entrenar y
sugiere con qué modelos hacerlo. En la app: *Datasets → Analizar antes de cargar* (archivo nuevo) o *Analizar y recomendar
modelos* (dataset ya cargado).

| Revisión | Cómo se detecta | Nivel |
|---|---|---|
| Columna objetivo | Columnas binarias (0/1, true/false), priorizadas por nombre (`IS_FRAUD`, `Class`, `label`…) | — |
| Fuga de etiqueta | Un árbol de profundidad 3 entrenado **sólo** con la columna alcanza AUC-PR ≥ 0,98 | Crítico (eliminar) |
| Nombre sospechoso | `alert`, `scenario`, `label`, `chargeback`, `resolution`… | Advertencia |
| Identificador numérico | Entero con > 50 valores y nombre tipo `_id`/`account`/`card`, o ≥ 98 % de valores únicos | Advertencia (eliminar) |
| Contador de tiempo | Correlación con el orden de las filas ≥ 0,98 (≥ 0,9 si el nombre es `time`/`step`/`fecha`) | Advertencia |
| Calidad | Constantes, texto ignorado, > 30 % nulos, duplicados, máximo > 100 × percentil 99 | Info / advertencia |
| Variable muy predictiva | AUC-PR individual entre 0,9 y 0,98 | Advertencia |
| Desbalance | Prevalencia y nº de positivos (< 10 = crítico) | Info / crítico |
| Prueba rápida | Regresión logística y XGBoost (150 árboles) sobre una muestra estratificada de hasta 200.000 filas | — |
| Variable dominante | ≥ 45 % de la importancia SHAP con ≥ 3 variables: se reentrena sin ella y se informa la caída de AUC-PR | Advertencia |
| Sin señal | Mejor AUC-PR < 1,5 × prevalencia | Advertencia (no entrenar aún) |

Entrega un **veredicto** (*apto*, *apto con advertencias* o *no apto*), la lista de columnas a eliminar, la preparación
sugerida y las **definiciones de modelo recomendadas** con sus hiperparámetros: XGBoost híbrido como candidato a
producción (umbral por recall ≥ 0,85 si la prueba rápida alcanza AUC-PR ≥ 0,7; si no, por F1), XGBoost con pesos y
Random Forest como comparación, y regresión logística como línea base. Isolation Forest y la red neuronal se marcan como
no recomendados cuando corresponde. Desde la misma página se crea la versión limpia del dataset y se encolan los
entrenamientos elegidos; la operación queda en la bitácora (`dataset_from_analysis`).

| Dataset | Veredicto | Hallazgos | Tiempo |
|---|---|---|---|
| `transactions.csv` (lavado de dinero, 1,3 M filas) | No apto | Fuga en `ALERT_ID` (AUC-PR 1,000 sola), 3 identificadores, contador `TIMESTAMP`, monto con el 84 % de la importancia | ~6 s |
| `accounts.csv` (10.000 cuentas) | Apto con advertencias | Sin señal: AUC-PR 0,16 ≈ azar 0,17; `ACCOUNT_ID` identificador | ~1 s |
| `creditcard.csv` (ULB) | Apto con advertencias | `Time` es contador; XGBoost híbrido como candidato | ~15 s |

API: `POST /api/v1/datasets/analyze` (CSV → informe y token), `GET /api/v1/datasets/analysis/{token}`,
`POST /api/v1/datasets/from-analysis` (crea la versión limpia), `GET /api/v1/datasets/{id}/analysis`. Los archivos
analizados que no se convierten en dataset se eliminan a las 24 horas. Desde Python:
```python
from fraudcore.precheck import analyze
r = analyze(pd.read_csv("transactions.csv"))   # r["verdict"], r["drop_columns"], r["recommendations"]["advice"]
```
Las recomendaciones son orientativas (muestra y modelos pequeños) y no reemplazan la preparación de variables: para
calcular comportamiento por entidad siguen `scripts/prepare_handbook.py` y `scripts/prepare_amlsim.py`.

## Trazabilidad con el documento
| Requisito | Implementación |
|---|---|
| OE1 flujo de alimentación en micro-lotes | `POST /api/v1/ingest/micro-batch`, `POST /api/v1/score/batch` |
| OE2 pérdida de efectividad / cambios en datos de mayor riesgo | `fraudcore/drift.py`, vista *Deriva* |
| OE3 entrenar, comparar, seleccionar (supervisados + anomalías) | `fraudcore/registry.py` (LogReg, árbol, RF, XGBoost, Isolation Forest, MLP), `training.py`, `evaluation.py` |
| OE4 / RF-05 explicación SHAP por alerta | `fraudcore/explain.py` |
| OE5 / RNF-09 API + tablero, OpenAPI | `backend/app/main.py`, `frontend/` |
| RF-01 ingesta lote y en línea | `routers/datasets.py`, `routers/scoring.py` |
| RF-02 limpieza, normalización, variables derivadas | `fraudcore/preprocessing.py` (hora, log-monto; monto relativo y frecuencia si hay `customer_id`) |
| RF-03/04 puntuación y alertas priorizadas | `services.score_frame`, `routers/alerts.py` |
| RF-06 tablero del analista | vistas *Alertas* y *Alerta #* |
| RF-07 bitácora inmutable | `audit.py`, triggers en `db.py` |
| RF-08 / RNF-04 roles + 2FA | `security.py` (JWT, TOTP), vista *Mi cuenta* |
| RF-09 indicadores | `GET /api/v1/metrics/overview`, *Tablero* |
| RF-10 reentrenamiento controlado | *Crear versión con retroalimentación* + promoción con umbrales |
| RNF-01 P95 ≤ 300 ms | `scripts/latency_test.py` |
| RNF-05 sin identificadores directos | `schema.EXCLUDED_COLUMNS` nunca se usan como variables |
| RNF-06 reproducibilidad | semilla, configuración y hash del conjunto de prueba guardados por modelo |
| Comprensión de los datos (CRISP-DM) | `fraudcore/precheck.py`, vista *Analizar antes de cargar* |

## Modelo en producción

El artefacto y su ficha están en [`models/`](models/README.md). En una instalación nueva se deja activo con
`python scripts/import_model.py models/hb2-d1-xgb-hibrido-recall85-v1.json` (verifica el SHA-256 antes de cargarlo).

`hb2-d1-xgb-hibrido-recall85-v1` (XGBoost + remuestreo híbrido, dataset Handbook con riesgo del terminal a **1 día**
de retraso de etiqueta, umbral elegido en validación para recall ≥ 0,85). Promovido el 9-11-2026 **cumpliendo RNF-02**
(recall 0,863 y AUC-PR 0,901 en prueba; bitácora #738), sin excepción. Reemplazó a `hb2-xgb-hibrido-v1` (retraso de
7 días), que había sido promovido con excepción porque no alcanzaba el criterio. El sistema puntúa transacciones con
el esquema Handbook; un payload ULB (V1…V28) recibe 422. Para volver a un modelo anterior basta promoverlo desde
*Modelos → Comparar y promover*.

## Resultados con el dataset Handbook (9-11-2026)

Entrenamiento con 814.453 transacciones (8 may–31 jul 2018, 7.126 fraudes, 0,875 %); partición estratificada 60/20/20,
semilla 42; prueba intacta de 162.891 transacciones con 1.425 fraudes. El período de entrenamiento es el mismo en
todas las variantes, así que sólo cambia el retraso de la etiqueta del terminal.

### Análisis de sensibilidad: retraso de la etiqueta del terminal

El riesgo del terminal (proporción de fraudes en 1, 7 y 30 días) sólo puede usar etiquetas ya conocidas. Con 7 días de
retraso, el 71 % de los fraudes no detectados en agosto eran de terminales comprometidos, por lo que se generaron
variantes con 3 y 1 día (`python -I scripts/prepare_handbook.py --delay N`). Mejor modelo de cada variante
(XGBoost híbrido, umbral por máx. F1):

| Retraso | AUC-PR prueba / ago / sep | Precisión prueba | Recall prueba | Recall ago | Recall por tipo, ago (monto · terminal · tarjeta) | FN ago | FP ago |
|---|---|---|---|---|---|---|---|
| 7 días | 0,762 / 0,749 / 0,754 | 0,898 | 0,689 | 0,684 | 0,935 · 0,648 · 0,707 | 844 | 260 |
| 3 días | 0,857 / 0,839 / 0,851 | 0,904 | 0,784 | 0,777 | 0,929 · 0,794 · 0,710 | 595 | 233 |
| **1 día** | **0,901 / 0,895 / 0,902** | **0,940** | **0,832** | **0,824** | 0,935 · **0,862** · 0,719 | **471** | **161** |

La mejora viene casi entera de los terminales comprometidos (recall 0,648 → 0,862); los fraudes por monto alto y por
tarjeta comprometida apenas cambian. Los demás modelos siguen la misma tendencia (Random Forest: AUC-PR 0,755 → 0,848 →
0,892; regresión logística: 0,569 → 0,701 → 0,766).

> **Advertencia.** El retraso de 1 día es optimista: el simulador conoce al día siguiente la etiqueta de **todos** los
> fraudes, incluidos los no detectados. En operación, las alertas pueden etiquetarse en un día si los analistas las
> resuelven a tiempo (requisito operativo), pero los fraudes no detectados sólo se conocen cuando el cliente reclama.
> El desempeño real esperable está entre las variantes de 1 y 7 días; preséntelas como análisis de sensibilidad.

### Modelos con retraso de 1 día

| Modelo (versión) | Remuestreo | Umbral | Precisión | Recall | F1 | AUC-PR | MCC | FP | FN | Ajuste |
|---|---|---|---|---|---|---|---|---|---|---|
| **XGBoost (`hb2-d1-xgb-hibrido-recall85-v1`) — en producción** | SMOTE + submuestreo | 0,535 (recall ≥ 0,85) | 0,879 | **0,863** | 0,871 | **0,901** | 0,870 | 170 | **195** | 4,5 s |
| XGBoost (`hb2-d1-xgb-hibrido-v1`) | SMOTE + submuestreo | 0,782 | **0,940** | 0,832 | **0,882** | **0,901** | **0,883** | **76** | 240 | 5,1 s |
| XGBoost (`hb2-d1-xgb-smote-v1`) | SMOTE | 0,431 | 0,923 | 0,835 | 0,877 | 0,894 | 0,877 | 99 | 235 | 25,5 s |
| Random Forest (`hb2-d1-rf-v1`) | ninguno | 0,551 | 0,923 | 0,836 | 0,877 | 0,892 | 0,877 | 99 | 234 | 167,0 s |
| XGBoost (`hb2-d1-xgb-v1`) | pesos de clase | 0,954 | 0,827 | 0,806 | 0,816 | 0,871 | 0,815 | 241 | 276 | 13,4 s |
| Regresión logística (`hb2-d1-logreg-balanced-v1`) | pesos de clase | 0,997 | 0,850 | 0,674 | 0,752 | 0,766 | 0,755 | 169 | 464 | 1,0 s |

**Validación temporal del modelo en producción** (meses no vistos, puntuados por la API):

| Lote | Transacciones | Fraudes | Alertas | Recall | Precisión | AUC-PR | Deriva |
|---|---|---|---|---|---|---|---|
| Prueba (referencia) | 162.891 | 1.425 | 1.400 | 0,863 | 0,879 | 0,901 | — |
| Agosto 2018 (lote #561) | 296.559 | 2.669 | 2.625 (0,89 %) | 0,856 | 0,870 | 0,895 | estable |
| Septiembre 2018 (lote #562) | 287.873 | 2.547 | 2.511 (0,87 %) | 0,864 | 0,876 | 0,902 | estable |

Recall por tipo de fraude en agosto: monto mayor a 220 = 0,959; terminal comprometido = 0,882; tarjeta comprometida =
0,781. De los 384 fraudes no detectados, 52 % son de terminales y 46 % de tarjetas comprometidas (septiembre: 53 % y
44 %). Frente al modelo de 7 días, detecta 460 fraudes más en agosto a cambio de 80 alertas falsas adicionales.

### Modelos con retraso de 7 días (versión anterior en producción)

| Modelo (versión) | Remuestreo | Umbral | Precisión | Recall | F1 | AUC-PR | MCC | FP | FN | Ajuste |
|---|---|---|---|---|---|---|---|---|---|---|
| XGBoost (`hb2-xgb-hibrido-v1`) — producción hasta el cambio | SMOTE + submuestreo | 0,655 | 0,898 | 0,689 | 0,780 | 0,762 | 0,785 | 112 | 443 | 6,6 s |
| Random Forest (`hb2-rf-v1`) | ninguno | 0,553 | 0,873 | 0,702 | 0,779 | 0,755 | 0,782 | 145 | 424 | 185,9 s |
| XGBoost (`hb2-xgb-smote-v1`) | SMOTE | 0,434 | 0,887 | 0,681 | 0,770 | 0,743 | 0,775 | 124 | 455 | 30,7 s |
| XGBoost (`hb2-xgb-v1`) | pesos de clase | 0,960 | 0,799 | 0,627 | 0,703 | 0,721 | 0,706 | 225 | 531 | 15,6 s |
| XGBoost (`hb2-xgb-recall85-v1`) | pesos de clase | 0,139 (recall ≥ 0,85) | 0,032 | 0,853 | 0,062 | 0,721 | 0,138 | 36.547 | 210 | 14,7 s |
| MLP (`hb2-mlp-smote-v1`, experimental) | SMOTE | 0,999 | 0,866 | 0,608 | 0,715 | 0,690 | 0,724 | 134 | 558 | 153,4 s |
| Regresión logística (`hb2-logreg-smote-v1`) | SMOTE | 0,930 | 0,638 | 0,597 | 0,617 | 0,573 | 0,614 | 482 | 574 | 1,4 s |
| Regresión logística (`hb2-logreg-balanced-v1`) | pesos de clase | 0,938 | 0,653 | 0,583 | 0,616 | 0,569 | 0,614 | 442 | 594 | 0,8 s |
| Isolation Forest (`hb2-iforest-v1`) | — (no supervisado) | 0,679 | 0,451 | 0,430 | 0,441 | 0,303 | 0,436 | 745 | 812 | 12,8 s |

Con 7 días ningún modelo cumplía RNF-02: forzar recall ≥ 0,85 producía ~36.500 falsos positivos (precisión 3 %). Con
1 día, el mismo procedimiento cuesta 170 falsos positivos (precisión 0,879): un modelo con mejor AUC-PR permite subir el
recall casi sin perder precisión.

**Hallazgos**
- Dataset más difícil que ULB: además de fraudes por monto, simula **terminales comprometidos** y **tarjetas
  comprometidas**, que sólo se detectan con variables de comportamiento. Las más influyentes (SHAP) en el modelo en
  producción son el monto promedio del cliente a 30 días, el riesgo del terminal a 7 días y el monto.
- **La rapidez con que se conocen las etiquetas importa más que el algoritmo**: pasar de 7 a 1 día sube el AUC-PR de
  0,762 a 0,901, más que cualquier cambio de modelo o remuestreo.
- Aquí **sí ayuda el remuestreo**: el híbrido (SMOTE + submuestreo) da el mejor AUC-PR y MCC, al revés que en ULB.
- El desempeño **se sostiene en el tiempo** en todas las variantes: sin deriva y con caídas de recall ≤ 0,01.
- Explicaciones interpretables: la misma transacción (alerta #6246, p = 0,9992) se explica por un terminal con 100 % de
  fraudes en su ventana de 7 días y un cliente que promedia $21 haciendo una compra de $147,70.

**Lecciones del proceso** (primera versión `hb-…`, conservada en el historial): un contador de tiempo absoluto como
variable y un período de calentamiento incompleto producían falsas alarmas de deriva y un modelo que «aprendía la
fecha»; además, la referencia de probabilidades para deriva se tomaba del propio entrenamiento (sobreajustado). Las
tres cosas se corrigieron (ver *Notas*).

## Resultados con el dataset ULB (9-11-2026)

Protocolo: partición estratificada 60/20/20 con semilla 42; remuestreo sólo en entrenamiento; umbral elegido en
validación; métricas sobre el conjunto de prueba intacto (56.962 transacciones, 98 fraudes, prevalencia real 0,17 %).

| Modelo (versión) | Remuestreo | Umbral por | Precisión | Recall | F1 | AUC-PR | MCC | FP | FN | Ajuste |
|---|---|---|---|---|---|---|---|---|---|---|
| **XGBoost (`real-xgb-recall85-v1`) — producción hasta el cambio a Handbook** | ninguno | recall ≥ 0,85 | 0,308 | **0,898** | 0,458 | **0,877** | 0,524 | 198 | **10** | 7,0 s |
| XGBoost (`real-xgb-v1`) | ninguno | máx. F1 | 0,930 | 0,816 | 0,870 | 0,877 | 0,871 | 6 | 18 | 10,0 s |
| XGBoost (`real-xgb-smote-v1`) | SMOTE | máx. F1 | 0,939 | 0,786 | 0,856 | 0,868 | 0,859 | 5 | 21 | 19,4 s |
| Random Forest (`real-rf-v1`) | ninguno | máx. F1 | 0,872 | 0,837 | 0,854 | 0,863 | 0,854 | 12 | 16 | 56,0 s |
| XGBoost (`real-xgb-hibrido-v1`) | SMOTE + submuestreo | máx. F1 | 0,889 | 0,816 | 0,851 | 0,828 | 0,852 | 10 | 18 | 4,7 s |
| MLP (`real-mlp-smote-v1`, experimental) | SMOTE | máx. F1 | 0,931 | 0,684 | 0,788 | 0,820 | 0,797 | 5 | 31 | 19,6 s |
| Regresión logística (`real-logreg-smote-v1`) | SMOTE | máx. F1 | 0,796 | 0,837 | 0,816 | 0,730 | 0,816 | 21 | 16 | 2,1 s |
| Regresión logística (`real-logreg-balanced-v1`) | pesos de clase | máx. F1 | 0,774 | 0,837 | 0,804 | 0,722 | 0,804 | 24 | 16 | 0,9 s |
| Isolation Forest (`real-iforest-v1`) | — (no supervisado) | máx. F1 | 0,214 | 0,337 | 0,262 | 0,136 | 0,267 | 121 | 65 | 5,6 s |

FP = falsos positivos (fricción al cliente); FN = fraudes no detectados (pérdida directa).

**Hallazgos**
- Los ensambles de árboles potenciados (XGBoost) logran el mejor AUC-PR (0,877), coherente con Alfaiz y Fati (2022).
  La regresión logística sirve como línea base interpretable; el detector de anomalías por sí solo es insuficiente.
- El remuestreo (SMOTE, híbrido) **no mejoró** a XGBoost con pesos de clase automáticos en este dataset.
- Con umbral por máx. F1 ningún modelo alcanzó recall ≥ 0,85 (RNF-02; máximo 0,837). Fijar el umbral en validación para
  recall ≥ 0,85 sobre el mismo XGBoost cumple el criterio (recall 0,898) a costa de 198 FP (0,35 % de alertas).
  Un objetivo de recall 0,90 se descartó: 3.064 FP (precisión 2,9 %) saturarían al equipo de análisis.
- Elegir entre `real-xgb-v1` (6 FP, 18 FN) y `real-xgb-recall85-v1` (198 FP, 10 FN) es una decisión de costo de negocio;
  se promovió el que cumple RNF-02 sin excepción. El cambio queda en la bitácora.

**Validación con un lote no visto** (`data/real/lote_prueba_real.csv`: 20.000 transacciones del conjunto de prueba, 35 fraudes),
puntuado por la API con `real-xgb-recall85-v1` cuando estaba en producción:

| Métrica | Lote | Evaluación | Diferencia |
|---|---|---|---|
| Recall | 0,886 (31/35) | 0,898 | −0,012 |
| Precisión | 0,301 | 0,308 | −0,007 |
| AUC-PR | 0,871 | 0,877 | −0,006 |
| MCC | 0,515 | 0,524 | −0,009 |

- 103 alertas (0,5 %); deriva **estable** (PSI de predicciones 0,0009); puntuación del modelo 0,008 ms/tx.
- La prioridad concentra los fraudes: 29 de las 31 alertas **críticas** (p ≥ 0,9) son fraude real (94 %);
  las 71 de prioridad baja aportan sólo 2 fraudes.
- Explicación SHAP típica de una alerta crítica: V14 muy negativa, V12 negativa y V4 positiva.

**Latencia de la API en línea** (`scripts/latency_test.py`, extremo a extremo con registro en BD y SHAP, medida con el
modelo ULB): P95 68 ms secuencial y 221 ms con 4 solicitudes concurrentes → **cumple RNF-01** (P95 ≤ 300 ms).
Un lote de 296.559 transacciones Handbook se procesa en ~81 s (incluye guardado y SHAP de 500 alertas), con 0,64 GB de
memoria máxima en la API.

**Limitación metodológica:** se compararon en prueba los objetivos de recall 0,90 y 0,85 antes de fijar 0,85
(valor definido en RNF-02). Para el informe, declare 0,85 como criterio de aceptación definido de antemano.

## Pruebas
```powershell
.\.venv\Scripts\python -m pytest            # 25 pruebas: core, API de extremo a extremo y análisis previo
.\.venv\Scripts\python scripts\latency_test.py --csv data\samples\handbook_muestra_1000.csv --n 300 --concurrency 4
```
Los registros de la última verificación (pruebas automatizadas, latencia y flujo de extremo a extremo sobre una
instalación limpia, 1-12-2026) están en [`docs/evidencias/`](docs/evidencias/README.md).

## Notas y límites del prototipo
- TLS (RNF-04): en despliegue, publicar detrás de un proxy HTTPS (IIS/nginx/Caddy) o `uvicorn --ssl-keyfile/--ssl-certfile`.
- SQLite serializa escrituras: adecuado para el prototipo; para mayor concurrencia use PostgreSQL (`FG_DATABASE_URL`).
  Los lotes se guardan en bloques de 20.000 filas con commit por bloque, para no retener el bloqueo de escritura, y el
  worker reintenta si la base está ocupada (antes, un lote de ~300 mil filas hacía caer el worker y con él la app).
- La referencia de probabilidades para deriva se calcula sobre **validación** (fuera de muestra); las referencias de los
  modelos previos se recalcularon con `scripts/fix_drift_reference.py`.
- Las variables de comportamiento del cliente y del terminal deben llegar **calculadas** en cada transacción; en
  operación real las proveería un almacén de variables (*feature store*) alimentado por el sistema transaccional.
- Las alertas de modelos anteriores siguen en la cola hasta que se resuelven (hoy, 9.397 alertas pendientes de varios
  modelos y lotes repetidos); la cola ordena por probabilidad sin distinguir el modelo que las generó.
- Con más de un millón de puntuaciones el tablero tarda varios segundos en cargar: los indicadores se calculan en
  cada visita sobre toda la tabla (conviene precalcularlos o usar índices adicionales).
- Los lotes se procesan en una sola solicitud; SHAP se calcula al puntuar para las 500 alertas de mayor prioridad (`FG_MAX_BATCH_EXPLANATIONS`); las demás se
  explican a demanda la primera vez que se abren, y la explicación se guarda en `score_explanations` y en la bitácora.
- `data/samples/sample_creditcard.csv`, `batch_normal.csv` y `batch_drift.csv` son sintéticos (sólo para demostración);
  `handbook_muestra_1000.csv` (1.000 transacciones de agosto de 2018, 30 fraudes) y `transaccion_prueba_fraude.*` provienen del
  lote Handbook y sirven para probar el modelo en producción; los modelos `logreg-base`, `xgb-smote` e `iforest` y la
  primera versión `hb-…` no son representativos. Las métricas válidas son las de los modelos `hb2-…` y `real-…`.

# Evidencias de pruebas — FraudGuard

Registros de verificación del prototipo (Fase 3, 1 de diciembre de 2026). Las tres primeras evidencias se generaron
sobre una **instalación limpia**: el repositorio clonado desde GitHub, una base de datos nueva y el modelo en
producción importado con `scripts/import_model.py`, sin usar la base de datos de desarrollo.

| Archivo | Qué verifica | Resultado |
|---|---|---|
| `pruebas_automatizadas_2026-12-01.txt` | Las 26 pruebas automatizadas (`python -m pytest -v`) sobre el repositorio recién clonado: núcleo de ML, API de extremo a extremo, explicación a demanda y análisis previo (casos CP-01 a CP-13 y CP-15 del informe) | 26 de 26 aprobadas |
| `latencia_rnf01_2026-12-01.txt` | RNF-01: latencia de la puntuación en línea, 300 solicitudes de extremo a extremo con registro en BD y SHAP | P95 de 57 ms en secuencia y 263 ms con 4 solicitudes concurrentes (criterio ≤ 300 ms): cumple |
| `flujo_extremo_a_extremo_2026-12-01.txt` | Flujo funcional con el modelo en producción: puntuación individual con explicación SHAP, lote de 1.000 transacciones, cola de alertas, resolución, indicadores, integridad de la bitácora y rechazo sin token | Todos los pasos según lo esperado |
| `../../models/hb2-d1-xgb-hibrido-recall85-v1.json` | RNF-02: métricas del modelo en el conjunto de prueba intacto y validación temporal en agosto y septiembre de 2018 | Exhaustividad 0,863 y AUC-PR 0,901 en prueba; 0,856 y 0,864 de exhaustividad en los meses no vistos |

Verificación adicional sobre la base de datos de desarrollo (1-12-2026): la cadena de hash de la bitácora de auditoría
es válida en sus 799 entradas (`GET /api/v1/audit/verify`).

## Cómo reproducirlas

```powershell
python -m pytest -v
python scripts/import_model.py models/hb2-d1-xgb-hibrido-recall85-v1.json
python run_all.py                     # en otra consola
python scripts/latency_test.py --csv data/samples/handbook_muestra_1000.csv --n 300 --concurrency 4
```

Los resultados de latencia dependen del equipo; estos se midieron en un portátil con Windows 11.

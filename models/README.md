# Modelo en producción

`hb2-d1-xgb-hibrido-recall85-v1`: XGBoost con remuestreo híbrido (SMOTE + submuestreo), entrenado con 814.453
transacciones del simulador del *Fraud Detection Handbook* (mayo a julio de 2018, retraso de etiqueta del terminal
de 1 día) y umbral elegido en validación para exhaustividad ≥ 0,85.

| Archivo | Contenido |
|---|---|
| `hb2-d1-xgb-hibrido-recall85-v1.joblib` | Artefacto del modelo (preprocesador, modelo, umbral, referencia de deriva y fondo para SHAP) |
| `hb2-d1-xgb-hibrido-recall85-v1.json` | Ficha del modelo: SHA-256 del artefacto, configuración, dataset de origen, variables, métricas en validación y prueba, validación temporal y versiones de las bibliotecas |

| Conjunto | Exhaustividad | Precisión | AUC-PR | MCC |
|---|---|---|---|---|
| Prueba intacta (162.891 tx, 1.425 fraudes) | 0,863 | 0,879 | 0,901 | 0,870 |
| Agosto 2018 (296.559 tx, no visto) | 0,856 | 0,870 | 0,895 | 0,862 |
| Septiembre 2018 (287.873 tx, no visto) | 0,864 | 0,876 | 0,902 | 0,869 |

## Uso en una instalación nueva

```powershell
python scripts/import_model.py models/hb2-d1-xgb-hibrido-recall85-v1.json
```

El script verifica el SHA-256 del artefacto antes de cargarlo, lo registra con su ficha, lo deja activo y anota la
operación en la bitácora. El modelo puntúa transacciones con el esquema Handbook; para probarlo use
`data/samples/transaccion_prueba_fraude.json` o `data/samples/handbook_muestra_1000.csv`.

Los `.joblib` son *pickles* de Python: importe solo artefactos de origen confiable. Se generó con Python 3.13,
scikit-learn 1.9.1 y XGBoost 3.4.1 (ver la ficha); con otras versiones puede no cargar.

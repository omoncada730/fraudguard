# Batería de QA destructiva

Pruebas que intentan romper FraudGuard. Están separadas de las 26 pruebas oficiales (`tests/`) porque
**una prueba que falla aquí es un defecto encontrado**, no un error de la prueba.

```
.venv\Scripts\python.exe -m pytest qa -v
```

Usa una base de datos y carpetas temporales propias; no toca `data/` ni `artifacts/`.

| Archivo | Qué ataca |
|---|---|
| `test_qa_seguridad.py` | Tokens falsificados, vencidos o malformados; matriz de permisos por rol; usuarios desactivados; inyección en el login; fuerza bruta; segundo factor; recorrido de rutas y nombres de archivo maliciosos; promoción forzada |
| `test_qa_entradas.py` | JSON y CSV malformados, valores extremos (NaN, Infinity, 1e308), columnas extra, lotes vacíos, anchos o con etiquetas inválidas, datasets inválidos, configuraciones fuera de rango, archivos borrados, filtros con tipos inválidos, límites negativos |
| `test_qa_concurrencia.py` | Puntuaciones, lotes y resoluciones simultáneas; dos workers compitiendo por un trabajo; micro-lote de 10.000 transacciones |
| `test_qa_zz_bitacora.py` | Triggers de inmutabilidad, borrado de puntuaciones y detección de manipulación directa de la bitácora (se ejecuta al final porque altera la base de prueba) |

"""fraudcore: núcleo de ML para detección de fraude bancario.

Módulos (arquitectura del informe, §4.4):
  M2 preparación de datos -> schema, preprocessing, resampling
  M3 motor de puntuación  -> registry, training, scoring
  M4 explicabilidad       -> explain
  OE2 deriva / efectividad -> drift
Es independiente de la web: puede usarse desde notebooks, la API o el worker.
"""

__version__ = "0.1.0"

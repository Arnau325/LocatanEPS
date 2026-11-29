# ADR 005 — Sostenibilidad y energías renovables transversales conmutables (82,5 % / 17,5 %)

- **Fecha:** 2026-11-29
- **Estado:** Aprobado

## Contexto

Con el sistema estabilizado sobre el catálogo real validado de Locatan (17 indicadores), se requiere dar un peso transversal e inherente a la sostenibilidad ambiental y las energías renovables en cualquier tipología de proyecto (fábricas, hoteles/resorts, centros logísticos, centros de datos, I+D y Modo libre), garantizando que:
1. No actúe como bloqueo obligatorio ni llegue a eclipsar ubicaciones operativamente excelentes.
2. Cualquier empresa pueda desactivarlo en un solo clic si no le interesa o no se ajusta a su caso.
3. Su impacto sea transparente tanto en el ranking como en el detalle regional, el comparador y el mapa.

## Decisiones adoptadas

1. **Separación declarativa por pilares (`pillar: operational | sustainability`) y ratio 82,5 % / 17,5 %:**
   - Todos los perfiles base y los 15 subtipos sectoriales reparten sus 100 puntos iniciales en **82,5 % para el núcleo operativo** y **17,5 % para sostenibilidad y renovables**.
   - Los factores de seguridad física básica frente a siniestros (`flood_exposure_pct` T100) y OPEX térmico directo (`mean_temperature_c` en CPDs y cadena de frío) permanecen en `pillar: operational` para que desactivar sostenibilidad no comprometa la viabilidad técnica del activo.
   - El 17,5 % sostenible pondera potencial renovable (`wind_capacity_factor_pct`), reutilización de suelo ya antropizado *brownfield* (`built_up_land_share_pct`), transporte intermodal limpio (`rail_line_distance_km`, `port_distance_km`) y menor presión hídrica (`domestic_water_use_per_capita`, `annual_water_use_m3`). La exposición T100 queda como único indicador de inundación, dentro del bloque operativo, para evitar ponderar dos veces el mismo riesgo regional.

2. **Interruptor global optativo (`sustainability_enabled`, `ON` por defecto):**
   - Activo de serie en todos los perfiles (incluido `Modo libre`), respetando cualquier override manual experto en los sliders individuales.
   - Al pasar a `OFF`, los pesos de `pillar: sustainability` pasan a `0 %` y el 100 % de la puntuación recae sobre el núcleo operativo.
   - El asesor híbrido NLU/Gemini (`advisor.py`) mantiene la cuota activa por defecto y propone `suggested_sustainability_enabled: false` cuando el usuario expresa en lenguaje natural que desea ignorar o prescindir de la sostenibilidad.

3. **Sub-índices auditables y visibilidad completa en interfaz:**
   - `scoring.py` calcula `operational_score`, `sustainability_score` y `sustainability_weight` conservando coherencia aditiva exacta con `score`.
   - La UI muestra el sello `🌱` en el Ranking, el desglose comparativo «Base operativa vs. Sostenibilidad y renovables» en el Detalle Regional y el Comparador, y un selector en el Mapa para alternar entre la capa de Idoneidad global y la de Sostenibilidad.


### Ajuste posterior: indicador de inundación único

Se retira T500 de los criterios y requisitos puntuables. Se mantiene la exposición T100 en el bloque operativo, y el peso que antes tenía T500 se redistribuye proporcionalmente entre los criterios sostenibles restantes para conservar el reparto 82,5 % / 17,5 %. El campo histórico puede permanecer en observaciones antiguas, pero ya no se solicita ni participa en análisis nuevos.

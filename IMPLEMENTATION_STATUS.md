# Estado de implementación de Plug&Place

## Estado actual

| Área | Entrega |
| --- | --- |
| Scoring | MCDA determinista con límites versionados, cobertura mínima del 45 %, descuento conservador por criterios faltantes, rango por faltantes, requisitos en tres estados, ranking por límite inferior y explicaciones basadas en evidencia. |
| Pipeline | Descubrimiento, piloto puntual y regional acotados, agregaciones regionales, QA y publicación atómica de snapshots Parquet. El modo en directo usa la caché SQLite de Locatan y calcula NUTS 2 a partir de sus subregiones NUTS 3. |
| Infraestructura | Lockfiles, Makefile, configuración CI y Compose. Compose se comprobó con `docker compose config`. La ejecución local se validó mediante los comandos del repositorio. |
| Presets especializados | Seis perfiles declarativos disponibles en directo y en la demo (`data_center`, `factory`, `logistics_hub`, `rd_center`, `theme_park` y `custom` en Modo libre) y quince subtipos sectoriales diferenciados. Cada preset documenta los 15 apartados metodológicos: objetivo empresarial, necesidades operativas, requisitos imprescindibles, preferencias, criterios relevantes y secundarios, justificación de pesos con marcaje explícito de hipótesis iniciales, indicadores no medibles y limitaciones metodológicas. |
| Sostenibilidad y restricciones | Cuota transversal inherente por defecto (**82,5 % operativa / 17,5 % sostenibilidad y renovables**) en los 6 perfiles y 15 subtipos, sin bloqueos obligatorios universales y con interruptor global optativo (`ON`/`OFF`) en un clic. Los criterios de seguridad básica (`flood_exposure_pct` T100) y OPEX térmico (`mean_temperature_c`) permanecen en el núcleo operativo, mientras que `wind_capacity_factor_pct`, `built_up_land_share_pct`, `rail_line_distance_km`, `port_distance_km`, `domestic_water_use_per_capita`, `annual_water_use_m3` y `flood_exposure_500y_pct` conforman el pilar sostenible con sub-puntuaciones auditables (`operational_score` y `sustainability_score`). |
| Cuestionarios e intérprete híbrido | Cuestionarios sectoriales deterministas en YAML resueltos por `resolve_profile` sin acoplar `scoring.py`. Endpoint híbrido `POST /api/v1/requirements/parse` con motor NLU determinista avanzado (negaciones, conversión de unidades/tiempos, hasta 2 alternativas cercanas y alertas de factores no medibles) e integración opcional con Gemini API (`GEMINI_API_KEY`) validada contra el catálogo. |
| API y contratos | Endpoints FastAPI bajo `/api/v1` (incluyendo soporte de `subtype_id` en `/coverage` y de `subtype_id` y `answers` en `/analyses`, más `/requirements/parse`), errores uniformes, límites de petición, CORS restringido y contratos OpenAPI/JSON Schema sincronizados con TypeScript (`frontend/types/generated.ts`). |
| Dashboard y UX | Modo guiado principal con selector de subtipo, cuestionario del proyecto, ficha metodológica integrada en bloques desplegables (acordeón), sección plegable de «Ajuste experto» con preservación de overrides manuales, mapa MapLibre con soporte UE-27 + Noruega (NUTS 2 y NUTS 3 con drill-down), ranking, comparador de hasta tres regiones y detalle regional enriquecido con influencia sectorial por criterio y verificaciones locales pendientes. |
| Geografía y datos | Fixture reproducible de UE-27 + Noruega en niveles NUTS 2 (251 regiones) y NUTS 3 (1.182 subregiones) sobre 18 métricas registradas (15 regionales y 3 requisitos locales de parcela: `grid_demand_capacity_mw`, `parcel_area_ha` y `water_demand_m3_day`). |

## Decisiones arquitectónicas registradas (`docs/decisions/`)

- [ADR 001](docs/decisions/001-base-arquitectura-presets-y-sostenibilidad.md): Creación de rama `presets` desde `main`, eliminación del enfoque de sostenibilidad obligatoria universal y arquitectura declarativa de presets + subtipos + cuestionarios.
- [ADR 002](docs/decisions/002-modelo-indicadores-subtipos-y-ux-guiada.md): Ampliación acotada de `config/metrics.yaml` (agua, temperatura, insolación y requisitos locales de parcela), matriz de 10 subtipos + Modo libre y priorización del modo guiado.
- [ADR 003](docs/decisions/003-experiencia-configurador-acordeon-y-detalle.md): Ficha metodológica en acordeón dentro de la barra lateral, preservación visual de overrides manuales sobre el cuestionario y bloque de verificaciones pendientes en el detalle regional.
- [ADR 004](docs/decisions/004-interprete-hibrido-nlu-y-catalogo-visible.md): Catálogo 100 % visible (incorporación formal de Logística e I+D), motor híbrido NLU + Gemini API opcional y configurador en dos pestañas («Elegir del catálogo» / «Describir proyecto»).
- [ADR 005](docs/decisions/005-sostenibilidad-transversal-conmutable.md): Cuota transversal 82,5 % operativa / 17,5 % sostenibilidad y renovables en todos los perfiles, interruptor optativo `ON`/`OFF` y sub-lectura en ranking, detalle, comparador y mapa.

## Locatan y datos reales

La CLI lee automáticamente `LOCATAN_API_KEY` del `.env` raíz con presupuesto de pago predeterminado a 0 y modo `--dry-run`. Cuatro indicadores cuentan con mapping verificado en el catálogo público de Locatan (`flat_land_share_pct`, `flood_exposure_pct`, `airport_distance_km`, `substation_distance_km`); el resto de métricas regionales y las tres métricas de emplazamiento (`scope: site`) siguen sin datos validados para el análisis en directo. El alcance de cada indicador se encuentra en [config/metrics.yaml](config/metrics.yaml).

## Pendientes para siguientes iteraciones

1. Ampliar los indicadores con datos reales para que los nuevos presets puedan alcanzar el umbral de publicación en más territorios.
2. Calibrar empíricamente con expertos sectoriales los pesos marcados como `is_hypothesis: true` y valorar en fases posteriores la ampliación opcional hacia perfiles propios adicionales (logística dedicada, centros de I+D, generación renovable) si el producto lo requiere.
3. Añadir conectores específicos para indicadores hoy declarados como no medibles (isócronas viarias interregionales, terminales ferroviarias/portuarias y series horarias térmicas) cuando existan fuentes con licencia compatible.

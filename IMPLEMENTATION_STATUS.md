# Estado de implementación de SiteOptima

## Estado actual (rama `presets`)

| Área | Entrega verificada |
| --- | --- |
| Presets especializados | Seis perfiles declarativos 100 % visibles (`data_center`, `factory`, `logistics_hub`, `rd_center`, `theme_park` y `custom` en Modo libre) y quince subtipos sectoriales diferenciados. Cada preset documenta los 15 apartados metodológicos: objetivo empresarial, necesidades operativas, requisitos imprescindibles, preferencias, criterios relevantes y secundarios, justificación de pesos con marcaje explícito de hipótesis iniciales, indicadores no medibles y limitaciones metodológicas. |
| Sostenibilidad y restricciones | Sin filtros ambientales ni de reserva renovable universales o bloqueantes. Los factores ambientales o energéticos (`flood_exposure_pct`, `protected_land_share_pct`, `water_stress_index`, `mean_temperature_c`, `solar_pv_potential_kwh_kwp`) actúan únicamente cuando tienen justificación operativa para el subtipo o son solicitados por el usuario. |
| Cuestionarios e intérprete híbrido | Cuestionarios sectoriales deterministas en YAML resueltos por `resolve_profile` sin acoplar `scoring.py`. Endpoint híbrido `POST /api/v1/requirements/parse` con motor NLU determinista avanzado (negaciones, conversión de unidades/tiempos, hasta 2 alternativas cercanas y alertas de factores no medibles) e integración opcional con Gemini API (`GEMINI_API_KEY`) validada contra el catálogo. |
| Scoring | MCDA determinista con límites fijos versionados, cobertura mínima del 80 %, intervalo por datos faltantes, requisitos regionales y de emplazamiento (`scope: site` → `unverified`), ranking conservador por límite inferior y explicaciones basadas en evidencia. |
| API y contratos | Once endpoints FastAPI bajo `/api/v1` (incluyendo soporte de `subtype_id` y `answers` en `/coverage` y `/analyses`, más `/requirements/parse`), errores uniformes, límites de petición, CORS restringido y contratos OpenAPI/JSON Schema sincronizados con TypeScript (`frontend/types/generated.ts`). |
| Dashboard y UX | Modo guiado principal con selector de subtipo, cuestionario del proyecto, ficha metodológica integrada en bloques desplegables (acordeón), sección plegable de «Ajuste experto» con preservación de overrides manuales, mapa MapLibre con soporte UE-27 + Noruega (NUTS 2 y NUTS 3 con drill-down), ranking, comparador de hasta tres regiones y detalle regional enriquecido con influencia sectorial por criterio y verificaciones locales pendientes. |
| Geografía y datos | Fixture reproducible de UE-27 + Noruega en niveles NUTS 2 (251 regiones) y NUTS 3 (1.182 subregiones) sobre 18 métricas registradas (15 regionales y 3 requisitos locales de parcela: `grid_demand_capacity_mw`, `parcel_area_ha` y `water_demand_m3_day`). |

## Decisiones arquitectónicas registradas (`docs/decisions/`)

- [ADR 001](docs/decisions/001-base-arquitectura-presets-y-sostenibilidad.md): Creación de rama `presets` desde `main`, eliminación del enfoque de sostenibilidad obligatoria universal y arquitectura declarativa de presets + subtipos + cuestionarios.
- [ADR 002](docs/decisions/002-modelo-indicadores-subtipos-y-ux-guiada.md): Ampliación acotada de `config/metrics.yaml` (agua, temperatura, insolación y requisitos locales de parcela), matriz de 10 subtipos + Modo libre y priorización del modo guiado.
- [ADR 003](docs/decisions/003-experiencia-configurador-acordeon-y-detalle.md): Ficha metodológica en acordeón dentro de la barra lateral, preservación visual de overrides manuales sobre el cuestionario y bloque de verificaciones pendientes en el detalle regional.
- [ADR 004](docs/decisions/004-interprete-hibrido-nlu-y-catalogo-visible.md): Catálogo 100 % visible (incorporación formal de Logística e I+D), motor híbrido NLU + Gemini API opcional y configurador en dos pestañas («Elegir del catálogo» / «Describir proyecto»).

## Locatan y datos reales

La CLI lee automáticamente `LOCATAN_API_KEY` del `.env` raíz con presupuesto de pago predeterminado a 0 y modo `--dry-run`. Cuatro indicadores cuentan con mapping verificado en el catálogo público de Locatan (`flat_land_share_pct`, `flood_exposure_pct`, `airport_distance_km`, `substation_distance_km`); el resto de métricas regionales y las tres métricas de emplazamiento (`scope: site`) figuran explícitamente como `fixture_only` / `unmapped` o `site_validation_pending` en [config/mappings/locatan.yaml](config/mappings/locatan.yaml) hasta validar series autorizadas (Locatan con clave de equipo / Eurostat).

## Pendientes para siguientes iteraciones

1. Integrar y consensuar con la rama de datos reales del equipo (`origin/Eric`) la validación autenticada de Locatan y fuentes Eurostat autorizadas para publicar el primer snapshot en `DATA_MODE=real`.
2. Calibrar empíricamente con expertos sectoriales los pesos marcados como `is_hypothesis: true` y valorar en fases posteriores la ampliación opcional hacia perfiles propios adicionales (logística dedicada, centros de I+D, generación renovable) si el producto lo requiere.
3. Añadir conectores específicos para indicadores hoy declarados como no medibles (isócronas viarias interregionales, terminales ferroviarias/portuarias y series horarias térmicas) cuando existan fuentes con licencia compatible.

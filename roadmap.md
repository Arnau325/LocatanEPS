# SiteOptima — Roadmap técnico y funcional

> **Documento de trabajo del equipo · v1.0 · 28/11/2026**  
> Nombre provisional: SiteOptima. Producto B2B de inteligencia geográfica para seleccionar regiones donde implantar nuevas instalaciones industriales y turísticas.  
> Estado: especificación inicial, no implementación. Los pesos, umbrales, plazos y tecnologías propuestos son decisiones revisables; los ejemplos de mediciones y respuestas internas son sintéticos.

## Índice

1. [Visión, alcance y objetivos](#1-visión-alcance-y-objetivos)
2. [Arquitectura modular](#2-arquitectura-modular)
3. [Repositorio y trabajo en paralelo](#3-repositorio-y-trabajo-en-paralelo)
4. [Contratos y modelo de datos](#4-contratos-y-modelo-de-datos)
5. [Módulo A — Geografía](#5-módulo-a--geografía)
6. [Módulo B — Proveedores y adquisición](#6-módulo-b--proveedores-y-adquisición)
7. [Módulo C — Indicadores y agregación](#7-módulo-c--indicadores-y-agregación)
8. [Módulo D — Perfiles empresariales](#8-módulo-d--perfiles-empresariales)
9. [Módulo E — Scoring y restricciones](#9-módulo-e--scoring-y-restricciones)
10. [Módulo F — Backend y API](#10-módulo-f--backend-y-api)
11. [Módulo G — Frontend](#11-módulo-g--frontend)
12. [Módulo H — IA y explicabilidad](#12-módulo-h--ia-y-explicabilidad)
13. [Módulo I — QA, seguridad y despliegue](#13-módulo-i--qa-seguridad-y-despliegue)
14. [Roadmap de ejecución y dependencias](#14-roadmap-de-ejecución-y-dependencias)
15. [Evolución hacia el producto final](#15-evolución-hacia-el-producto-final)
16. [Demo, entregables y checklist](#16-demo-entregables-y-checklist)
17. [Fuentes y decisiones pendientes](#17-fuentes-y-decisiones-pendientes)

---

## 1. Visión, alcance y objetivos

### 1.1 Problema

Una empresa que quiere construir una fábrica, centro de datos, parque de atracciones u otra instalación necesita comparar mercados, accesibilidad, talento, suelo, energía y restricciones territoriales. La información está dispersa y no es directamente comparable. SiteOptima convierte esa información en una evaluación regional transparente y personalizada.

**Propuesta de valor:** reducir el universo inicial de regiones candidatas y explicar por qué unas merecen un estudio más detallado. No sustituye la diligencia técnica, ambiental, legal o financiera de una implantación real.

### 1.2 Flujo del usuario

1. Selecciona sector (`industrial` o `tourism`) y tipo de instalación.
2. Selecciona territorio (UE-27 como primera aproximación a Europa, uno o varios países compatibles, o una región para profundizar).
3. Define requisitos estrictos y prioridades; revisa los pesos sugeridos.
4. Ejecuta un análisis sobre datos regionales previamente preparados.
5. Visualiza un mapa coroplético, ranking, cobertura de datos y estado de restricciones.
6. Consulta una región: métricas originales, fuentes, contribuciones, incertidumbre y posibles inconvenientes.
7. Compara hasta tres regiones, modifica prioridades y observa cómo cambia el ranking.
8. En una versión posterior, guarda escenarios, exporta un informe y profundiza hacia municipios y emplazamientos concretos.

### 1.3 Alcance del MVP (P0)

- Perfiles: centro de datos, fábrica generalista y parque de atracciones.
- Geografía: NUTS 2 en los países que superen el control de datos. Preparar geometrías de UE-27; no afirmar que toda la UE es evaluable si faltan indicadores. Demo real en Cataluña/España o un subconjunto europeo validado. Comparar unidades del mismo nivel.
- 8–15 indicadores reales validados como objetivo inicial; priorizar al menos un indicador material de Locatan en cada perfil habilitado y mostrar su procedencia. Si no se alcanza cobertura suficiente, reducir territorio o perfiles, no inventar datos.
- Ranking de idoneidad 0–100, estado de requisitos, porcentaje de datos disponibles, intervalo de puntuación posible, mapa, detalle y comparador.
- Pesos ajustables, normalización reproducible, datos versionados, contrato de API estable, demo sin dependencia de llamadas externas en directo (si licencias permiten snapshot).

### 1.4 Fuera del MVP

Autenticación multiempresa, facturación, búsqueda parcelaria masiva, presupuestos de construcción, cálculo de rentabilidad, predicción de demanda mediante ML, optimización de carteras, rutas logísticas detalladas y asistente conversacional completo. Se incorporan tras validar el núcleo.

### 1.5 Indicadores de éxito propuestos

| Indicador | Objetivo MVP |
|---|---|
| Flujo principal | Completo de configuración a mapa y comparación |
| Cobertura ponderada por criterios | ≥80% para publicar un score provisional; requisitos obligatorios tratados aparte |
| Datos reales | Cada perfil activo usa datos de Locatan con fuente visible y métricas comparables |
| Trazabilidad | 100% de métricas observadas con proveedor y referencia, fecha/periodo cuando se conozcan |
| Latencia del análisis | p95 <2 s para ≤500 regiones sobre snapshot local, objetivo a medir |
| Reproducibilidad | Mismo snapshot, perfil y petición → mismo ranking |
| Robustez | Fallo de proveedor no convierte datos desconocidos en ceros ni inventa resultados |

---

## 2. Arquitectura modular

Principios: arquitectura hexagonal ligera, contratos primero, un motor de scoring común, dependencias en una sola dirección y desacoplamiento entre adquisición y análisis. Empezar con monolito modular; no microservicios para la hackathon.

```mermaid
flowchart TD
  UI[Frontend Next.js + MapLibre] --> API[FastAPI / API interna]
  API --> APP[Servicio de análisis]
  APP --> P[Registro de perfiles y métricas]
  APP --> S[Motor puro de scoring]
  APP --> R[Repositorio de snapshots]
  API --> G[Repositorio de geometrías]
  APP --> E[Explicaciones deterministas / IA opcional]
  L[Locatan] --> ETL[ETL / adaptadores]
  ES[Eurostat / fuentes autorizadas] --> ETL
  GIS[GISCO / OSM] --> GEO[Geometrías y muestreo]
  GEO --> ETL
  GEO --> G
  ETL --> C[Agregación y control de calidad]
  C --> R
```

### Stack

| Capa | MVP | Producto final |
|---|---|---|
| Frontend | Next.js + TypeScript + Tailwind | Igual, diseño accesible y multiidioma |
| Mapas | MapLibre GL JS + GeoJSON simplificado | Vector tiles / PMTiles según volumen |
| API | FastAPI, Pydantic, Python 3.12 | Igual, API versionada y autenticación |
| Datos | Pandas, NumPy, PyArrow, GeoPandas, Shapely, HTTPX | ETL incremental y workers |
| Persistencia | Parquet + JSON/GeoJSON + manifest de snapshot | PostgreSQL/PostGIS + almacenamiento de objetos |
| Pruebas | Pytest, Vitest, Playwright | CI, regresiones de datos y carga |
| Despliegue | Docker para backend; frontend y backend compatibles con HTTPS | Entornos separados, observabilidad, backups |

**Dos rutas de ejecución:** offline = descargar, transformar, validar, publicar snapshot; online = leer snapshot, aplicar perfil, filtrar y puntuar. El análisis no realiza peticiones masivas a proveedores. El enriquecimiento en vivo es un servicio separado y limitado (P1/P2).

---

## 3. Repositorio y trabajo en paralelo

```text
siteoptima/
├── roadmap.md
├── README.md
├── .env.example
├── .gitignore
├── compose.yaml
├── Makefile
├── contracts/
│   ├── openapi.json
│   ├── observation.schema.json
│   ├── snapshot.schema.json
│   └── fixtures/
│       ├── regions.geojson
│       ├── observations.json
│       ├── analysis-request.json
│       └── analysis-response.json
├── config/
│   ├── metrics.yaml
│   ├── profiles/
│   │   ├── data_center.yaml
│   │   ├── factory.yaml
│   │   └── theme_park.yaml
│   └── mappings/locatan.yaml
├── backend/
│   ├── pyproject.toml
│   ├── app/
│   │   ├── main.py
│   │   ├── api/             # HTTP, Pydantic, errores
│   │   ├── application/     # Orquestación, casos de uso
│   │   ├── domain/          # Modelos, scoring, perfiles
│   │   ├── ports/           # Interfaces Repository/Provider
│   │   ├── infrastructure/  # Repositorios Parquet/PostGIS
│   │   ├── geo/             # Geometría, muestreo
│   │   ├── providers/       # Locatan, Eurostat, etc.
│   │   ├── etl/             # Descubrimiento, ingesta, agregación
│   │   └── explanation/     # Plantillas + IA opcional
│   └── tests/
├── frontend/
│   ├── app/
│   ├── components/
│   │   ├── configurator/
│   │   ├── map/
│   │   ├── ranking/
│   │   └── comparison/
│   ├── lib/api/
│   ├── types/generated.ts
│   └── tests/
├── scripts/                 # CLI de datos y validación
├── data/                    # Fuera de Git salvo fixtures autorizados
│   ├── raw/
│   ├── staging/
│   └── snapshots/
├── docs/
│   ├── data-dictionary.md
│   ├── decisions/           # ADRs
│   └── demo-script.md
└── .github/workflows/ci.yml
```

### Reparto propuesto para cuatro personas (adaptar al tamaño real)

| Equipo | Propiedad | Puede comenzar con | Entrega a |
|---|---|---|---|
| A — Datos/GIS | Módulos A, B, C; `geo`, `providers`, `etl` | OpenAPI externo, geometrías y contrato de observación | B/C: snapshot validado |
| B — Algoritmo | D, E; `domain`, `config/profiles` | Fixtures sintéticos y contrato de métricas | C: servicio de scoring puro |
| C — Backend/infra | F, I; `api`, `application`, `infrastructure` | Repositorio mock y scoring stub | D: API interna real/mock |
| D — Frontend | G, H visual; `frontend` | GeoJSON y JSON de análisis mock | C: integración y feedback de contrato |

Si sois tres, combinar algoritmo y backend; si sois cinco, separar GIS/adquisición de agregación/QA de datos. El responsable de IA puede ser compartido tras P0.

### Acuerdos para evitar bloqueos

- Congelar v1 de contratos y fixtures al inicio. Cambios incompatibles: PR acordada por consumidores; cambios aditivos opcionales son preferibles.
- Ramas cortas `feat/data-locatan`, `feat/scoring`, `feat/api`, `feat/map`; integrar temprano y usar PR pequeñas.
- Frontend con `NEXT_PUBLIC_USE_MOCKS=true` en desarrollo; backend con `DATA_MODE=fixture`. Los mocks deben usar exactamente el contrato de producción y mostrar etiqueta de demostración.
- El motor no importa HTTPX, FastAPI ni GeoPandas; recibe métricas/criterios y devuelve resultados. El frontend no conoce claves de Locatan.
- Un propietario por archivo de contrato/configuración compartido; decisiones breves en `docs/decisions/`.
- Definition of Done común: código revisado, prueba automatizada, ejemplo documentado, sin secretos, integrado en `main`, sin datos sintéticos presentados como reales.

---

## 4. Contratos y modelo de datos

### 4.1 Identificadores y unidades

- `region_id`: código NUTS 2024 para NUTS; LAU prefijado por país cuando se incorpore. El par `(region_id, geography_version)` identifica una región. No unir por nombre.
- `metric_id`: identificador interno estable en `snake_case`; no equivale automáticamente a un campo de Locatan.
- `snapshot_id`, `profile_version`, `algorithm_version`: identifican exactamente los datos y reglas evaluados.
- Coordenadas HTTP Locatan `lat`, `lng`; GeoJSON `[longitude, latitude]` en EPSG:4326. Áreas europeas en CRS equivalente (p. ej. EPSG:3035), nunca grados cuadrados.
- Convención: porcentajes crudos 0–100 con unidad `%`; utilidades internas 0–1; puntuación pública 0–100; `null` para desconocido. Distancias en km, tiempos en min, potencia en MW tras conversiones verificadas.

### 4.2 Entidades

| Entidad | Campos mínimos |
|---|---|
| Region | id, name, country_code, level, parent_id, geography_version, area_km2, geometry_ref |
| MetricDefinition | id, label, unit, scope, aggregation, utility_type, bounds, source_priority, max_age, version |
| Observation | region_id o point_id, metric_id, value, status, source, source_url, licence, dataset_vintage, fetched_at, spatial_coverage, quality_flags |
| FacilityProfile | id, sector, name, version, criterios, pesos, restricciones permitidas |
| SnapshotManifest | id, created_at, geography_version, metric_registry_version, regions, providers, checksums, QA summary, mode |
| Analysis | id, canonical_request, snapshot_id, algorithm_version, profile_version, created_at |
| RegionResult | region_id, score, score_min, score_max, data_coverage, constraint_status, status, contributions, missing_metrics |

### 4.3 Observación normalizada (fixture ilustrativo)

```json
{
  "region_id": "ES51",
  "metric_id": "flat_land_share_pct",
  "value": 64.0,
  "unit": "%",
  "status": "ok",
  "provider": "fixture",
  "source": "synthetic_fixture",
  "source_url": null,
  "licence": null,
  "dataset_vintage": null,
  "fetched_at": null,
  "spatial_coverage": 0.95,
  "quality_flags": ["synthetic"],
  "method_version": "1.0.0"
}
```

Estados internos mínimos: `ok`, `absent`, `out_of_coverage`, `licence_restricted`, `failed`, `stale`, `insufficient_coverage`, `unmapped`. Preservar estado original del proveedor. Solo `ok` con valor válido y suficiente calidad se puntúa; una ausencia solo se convierte en cero si la definición del indicador y la cobertura prueban ausencia real de la entidad medida. No inferirlo del estado por defecto.

### 4.4 Interfaces entre módulos (Python, pseudocódigo de contrato)

```python
from typing import Protocol, Iterable, Sequence

class RegionRepository(Protocol):
    def list_regions(self, territory, level, snapshot_id) -> Sequence[Region]: ...

class ObservationRepository(Protocol):
    def load(self, snapshot_id, region_ids, metric_ids) -> Sequence[Observation]: ...

class DataProvider(Protocol):
    async def discover(self) -> dict: ...
    async def fetch(self, request) -> Sequence[Observation]: ...

class ScoringEngine(Protocol):
    def evaluate(self, regions, observations, profile, weights, constraints, policy) -> Sequence[RegionResult]: ...
```

Los tipos nombrados se definen en `domain/models.py`. Los adaptadores traducen formatos externos a tipos internos; las funciones de scoring nunca reciben JSON de Locatan directamente.

---

## 5. Módulo A — Geografía

**Responsable:** equipo A. **Entrada:** límites territoriales versionados. **Salida:** catálogo regional, GeoJSON y puntos de muestreo. **Independiente de Locatan.**

- [ ] A01 Descargar polígonos NUTS 2024 de GISCO (NUTS 2 para Europa; NUTS 3 y LAU después). Registrar URL, versión y licencia.
- [ ] A02 Filtrar por países objetivo y nivel; comprobar regiones ultraperiféricas y territorios sin estadísticas. La primera opción «Europa» significa UE-27; ampliación explícita a otros países tras QA.
- [ ] A03 Reparar geometrías inválidas, comprobar IDs únicos, país y relaciones padre-hijo. Mantener multipolígonos/islas.
- [ ] A04 Guardar geometrías de cálculo sin simplificar y copia simplificada para frontend; comprobar validez y desviación de área.
- [ ] A05 Crear índice espacial, área terrestre y puntos de muestreo reproducibles en CRS equivalente. Recortar celdas al territorio y ponderar por área terrestre; separar puntos para análisis poblacional.
- [ ] A06 Implementar CLI `prepare-geography` y pruebas de regiones costeras, pequeñas e insulares.

**Estrategia de muestreo:** piloto de 3–5 regiones diversas con 5–10 celdas por región para estimar coste y cobertura. Aumentar según heterogeneidad; en producción usar paso espacial común o muestreo estratificado y comprobar convergencia al refinar. No equiparar una rejilla escasa a un censo exhaustivo.

**Criterios de aceptación:** el GeoJSON carga en MapLibre; IDs coinciden con tablas; puntos dentro de geometría válida; ningún punto marino se usa como representante de suelo; mismo input y semilla generan mismos puntos.

## 6. Módulo B — Proveedores y adquisición

**Responsable:** equipo A. **Entrada:** catálogo y puntos/regiones. **Salida:** observaciones crudas y normalizadas, informe de disponibilidad y coste. **No calcula scores.**

### 6.1 Locatan: fase de descubrimiento obligatoria (bloquea datos reales, no los demás módulos)

La documentación oficial confirma cobertura física europea en algunas capas y especial profundidad de estadísticas en Cataluña y Andorra. No hay garantía de que cada país, punto o campo tenga valores ni de que Search soporte NUTS 2. Consultar matriz y verificar con peticiones reales antes de prometer una cobertura.

| Operación documentada | Uso |
|---|---|
| `GET /v1/meta/fields` | Catálogo público Fetch y presets |
| `GET /v1/catalog/fields` | Campos por operación, texto, capa, granularidad; paginar con cursor |
| `GET /v1/catalog/sets` | Conjuntos de elementos para Proximity |
| `GET /v1/coverage/country?country=ES` | Cobertura configurada, grains Search y capacidades |
| `POST /v1/fetch` | Indicadores puntuales por coordenadas o dirección |
| `POST /v1/search` | Estadísticas de áreas administrativas compatibles |
| `POST /v1/proximity` | Distancias y cribado sobre conjuntos disponibles |
| `GET /v1/areas/lookup` | Identificadores de áreas cuando esté habilitado |
| `POST /v1/enrich` / `POST /v1/parcels/search` | Parcelas (P2, solo si país y licencia lo permiten) |

Base URL: `https://www.locatan.com`; clave solo en servidor. Referencias [L1–L8] al final.

Prueba de arranque basada en la forma de petición documentada:

```bash
export LOCATAN_API_BASE=https://www.locatan.com
# Cargar LOCATAN_API_KEY desde un gestor de secretos o entorno local.
curl -fsS "$LOCATAN_API_BASE/v1/meta/fields" > catalog.json
curl -fsS "$LOCATAN_API_BASE/v1/coverage/country?country=ES" > coverage-es.json
curl -fsS "$LOCATAN_API_BASE/v1/fetch" \
  -H "Authorization: Bearer $LOCATAN_API_KEY" \
  -H 'Content-Type: application/json' \
  --data '{"lat":41.4036,"lng":2.1744,"fields":["elevation_m"]}'
```

`elevation_m` está documentado. El resto de nombres de métricas de este roadmap son **IDs internos**, no campos externos garantizados. Los ejemplos de Fetch anteriores no se han ejecutado con credenciales.

- [ ] B01 Obtener OpenAPI oficial y guardar su versión/hash. Descargar catálogo y recorrer paginación de campos (`operation=fetch/search/enrich`, `limit`, `cursor`). Descubrir sets de proximidad.
- [ ] B02 Construir `field_inventory.csv`: clave exacta, descripción, operación, unidad, granularidad, cobertura, licencia, frescura, coste, estado de validación.
- [ ] B03 Probar coordenadas representativas en Cataluña, resto de España y al menos dos países europeos; conservar respuestas autorizadas de ejemplo y estados. Comprobar unidades, campos faltantes, esquema y latencia.
- [ ] B04 Crear `config/mappings/locatan.yaml`: cada métrica interna se vincula a campo(s) real(es), operación, transformación, unidad, agregación y condición de cobertura. Sin mapping verificado → `unmapped`.
- [ ] B05 Implementar cliente HTTPX con timeout, límite de concurrencia configurable (arrancar bajo), retries limitados para errores transitorios, backoff y `Retry-After`; no reintentar 401/403/422 automáticamente. Reutilizar clave de idempotencia y cuerpo exactos en operaciones de pago según documentación.
- [ ] B06 Medir presupuesto y límites de hackathon; calcular coste por región antes de lotes. Presupuesto por ejecución y corte automático; `dry-run` que no facture. Verificar si se permiten batch/export y persistencia.
- [ ] B07 Implementar cache si licencias lo permiten, con clave por operación, parámetros canónicos, precisión del punto, versión del catálogo y vigencia. No cachear errores como datos válidos.
- [ ] B08 Entregar observaciones normalizadas con procedencia, estado y flags de calidad. Registrar request ID, latencia y coste sin exponer claves.

Precios públicos de referencia en la fecha del documento: Fetch y proximidad en línea recta sin cargo; Search por página tiene precio publicado (0,05 €); otras operaciones pueden facturar. No tratar estos precios como condiciones de la hackathon; confirmar con Locatan [L5]. Las licencias dependen de la fuente [L6].

### 6.2 Fuentes complementarias (solo si bases de hackathon y licencias lo autorizan)

| Fuente | Dato | Implementación |
|---|---|---|
| GISCO | Límites NUTS/LAU; servicios geográficos | Descarga versionada, unión por código |
| Eurostat `edat_lfse_04` | Nivel educativo NUTS 2 | ISCED, edad 25–64 y ambos sexos; verificar filtros y unidad |
| Eurostat `demo_r_d2jan` | Población por edad NUTS 2 | Seleccionar año comparable y grupos de edad sin solapamiento |
| Eurostat `tour_occ_nin2` | Noches en alojamiento turístico (catálogo actual indica NUTS 3) | Validar granularidad y sumar hijos no solapados a NUTS 2 si procede |
| Eurostat `lfst_r_lfu3rt` | Desempleo regional | Verificar dimensiones y periodo; indicador contextual, no disponibilidad de habilidades |
| OSM / GISCO servicios | POI, transporte y equipamientos | Preferir conjuntos Locatan si disponibles; deduplicar y respetar atribución |
| Idescat | Estadísticas educativas y municipales de Cataluña | Solo granularidad y versión verificadas |

No interpretar estudios superiores como número de ingenieros ni estadística turística como visitas a un parque concreto. No sustituir un campo faltante por una proxy silenciosa: registrar metodología y nombre correcto.

### 6.3 Control de extracción

CLI prevista: `discover-fields`, `probe-coverage`, `collect --countries ES --profile data_center --dry-run`, `build-snapshot`, `validate-snapshot`, `publish-snapshot`. Cada tarea se puede reanudar desde checkpoints. Guardar datos brutos solo si autorizados, de otro modo conservar únicamente metadatos y derivados permitidos.

**Aceptación B:** al menos una llamada real autenticada con un campo relevante, inventario auditado, cobertura por país, parser probado con `ok`, `null`, errores y paginación, presupuesto controlado. Si falla el acceso, publicar fixtures claramente marcados y bloquear la etiqueta de «datos reales».

---

## 7. Módulo C — Indicadores y agregación

**Responsable:** equipo A con B. **Entrada:** observaciones y geometrías. **Salida:** matriz de características regionales y manifest. Definir cada indicador antes de usarlo en un perfil.

### 7.1 Registro propuesto de indicadores

Estado de origen: `L?` = buscar campo/set en Locatan y probarlo (no confirmado a nivel de clave ni cobertura); `E` = dataset Eurostat identificado, validar filtros y datos; `X` = posible fuente complementaria autorizada. `P0` es candidato prioritario, no promesa de disponibilidad. Los límites de utilidad se fijan tras explorar datos y documentar criterio empresarial.

| ID interno | Unidad | Dirección | Agregación / significado | Origen | Fase |
|---|---|---|---|---|---|
| `flat_land_share_pct` | % | ↑ | Fracción terrestre con pendiente ≤ umbral configurable de referencia | L? terreno | P0 |
| `flood_exposure_pct` | % | ↓ | Superficie expuesta según una definición y periodo de retorno homogéneos | L? riesgos | P0 |
| `protected_land_share_pct` | % | ↓ | Superficie bajo figuras protegidas definidas y comparables; no equivale a suelo ilegal | L?/X | P0 |
| `airport_distance_km` | km | ↓ | Mediana ponderada desde celdas candidatas a aeropuertos definidos | L? proximity | P0 |
| `road_access_distance_km` | km | ↓ | Mediana a enlaces de vías principales, no mera distancia al eje si se conoce el enlace | L?/X | P0 |
| `city_distance_km` | km | ↓ | Mediana a ciudades definidas por población o área urbana | L?/X | P0 |
| `substation_distance_km` | km | ↓ | Mediana a subestaciones comparables; proxy, no capacidad | L? proximity | P0 |
| `grid_demand_capacity_mw` | MW | ↑ | Capacidad de demanda documentada por nodo; no exportación ni reserva garantizada | L? energía | P1 o P0 si validado |
| `broadband_coverage_pct` | % | ↑ | Cobertura de una tecnología/velocidad explícita, ponderada según denominador | L?/X | P0/P1 |
| `population_total` | hab. | ↑ | Total regional, indicador contextual de mercado | E/L? | P0 |
| `population_0_19` | hab. | ↑ | Total residentes de 0–19, proxy parcial de mercado familiar | E/L? | P0 |
| `tertiary_education_pct` | % | ↑ | ISCED 5–8, residentes 25–64; no habilidad específica | E/L? | P0 |
| `tourism_nights_year` | noches/año | ↑ | Noches de alojamiento en un año comparable | E/L? | P0 |
| `industrial_land_share_pct` | % | ↑ | Suelo de uso industrial según clasificación compatible; no parcelas disponibles | L?/X | P1 |
| `port_distance_km` | km | ↓ | Mediana a puertos comerciales definidos | L?/X | P1 |
| `rail_access_distance_km` | km | ↓ | Mediana a terminales de mercancías o estaciones según perfil | L?/X | P1 |
| `working_age_population` | hab. | ↑ | Residentes 20–64, proxy de mercado laboral potencial | E/L? | P1 |
| `technical_education_pct` | % | ↑ | Población con cualificación técnica según definición comparable | E/X | P1 |
| `mean_temperature_c` | °C | objetivo | Media climática de periodo fijo; perfil térmico más detallado P2 | L?/X | P1 |
| `annual_solar_irradiation` | kWh/m²/año | ↑ | Radiación según plano y periodo definidos | L? | P2 |
| `industrial_land_cost_eur_m2` | €/m² | ↓ | Precios de suelo industrial comparables, no alquiler residencial | L?/X | P2 |
| `labor_cost_eur_hour` | €/h | ↓ | Coste laboral sectorial comparable, no renta familiar | E/X | P2 |
| `catchment_population_60min` | hab. | ↑ | Población accesible por red de transporte, sin doble conteo | L?/X | P2 |
| `water_supply_capacity` | unidad a definir | ↑ | Capacidad de servicio verificada; no proximidad a río | L?/X | P2 |

Los indicadores con definición insuficiente no se habilitan hasta que tenga sentido su unidad, fuente y utilidad. Prohibido inferir suelo edificable o capacidad de conexión a partir de distancias.

### 7.2 Agregación correcta

- Variables continuas: media ponderada por área de celdas válidas; reportar percentiles cuando sean relevantes. Para accesibilidad de demanda, usar población como ponderación cuando existan datos adecuados.
- Indicador de proporción: `sum(peso * indicador_booleano) / sum(peso_valido) * 100`. Registrar cobertura espacial `sum(peso_valido)/sum(peso_total)` y método.
- Población y noches: sumar unidades no solapadas; si existe valor regional oficial, usarlo directamente. No sumar el mismo dato municipal devuelto por cada punto.
- Educación: sumar numeradores y denominadores compatibles o usar tasa oficial; no promediar porcentajes municipales sin población correspondiente.
- Energía: deduplicar nodos por identificador; no sumar capacidades repetidas ni presentar disponibilidad simultánea en el mismo emplazamiento como probada.
- Distancias: no mezclar distancia geodésica con tiempo de viaje; cada una tiene métrica independiente. Restringir sets a clases de POI adecuadas; considerar elementos al otro lado de fronteras si el caso de uso lo exige.
- Suelo/riesgos: una fracción regional favorable no verifica que exista una parcela con todas las características conjuntas. La fase local comprobará intersecciones espaciales y requisitos de contigüidad.
- Datos temporales: fijar año de referencia por métrica; conservar vintage, marcar datos antiguos y no combinar definiciones incompatibles. Revisar correspondencia de NUTS 2021/2024 antes de joins.

### 7.3 Pipeline y publicación

- [ ] C01 Crear registro `metrics.yaml` con unidad, rango válido, normalización, agregación, fuente y vigencia por métrica.
- [ ] C02 Normalizar tipos/unidades y unir IDs territoriales; generar tabla de auditoría de conversiones.
- [ ] C03 Calcular indicadores regionales; registrar número de muestras y cobertura espacial. Umbral inicial propuesto: 80% de peso espacial observado para indicadores derivados de rejilla, revisable tras piloto.
- [ ] C04 QA: claves únicas, rangos, nulos, años, coberturas, trazabilidad y consistencia de regiones/países.
- [ ] C05 Generar `observations.parquet`, `regions.parquet`, `geometry.geojson`, `manifest.json`, `coverage_report.json` y `qa_report.json`. Mantener manifest con checksums y modo `real`/`fixture`.
- [ ] C06 Publicar de forma atómica el snapshot validado, conservar el anterior y permitir rollback. No sobrescribir snapshot activo durante consultas.

**Aceptación C:** sin duplicados por `(region_id, metric_id)` dentro del snapshot; uniones completas o faltantes explicados; valores normalizados reproducibles; ningún dato sintético mezclado en ranking real.

---
## 8. Módulo D — Perfiles empresariales

**Responsable:** equipo B. **Entrada:** registro de métricas. **Salida:** perfiles declarativos versionados. **Puede comenzar con fixtures.**

Cada perfil es un conjunto de criterios, pesos iniciales y restricciones configurables. Añadir un tipo de instalación no debe exigir modificar el motor de scoring ni el frontend. Los pesos siguientes son propuestas de diseño, no conclusiones de estudios sectoriales.

### 8.1 Pesos iniciales (candidatos P0)

| Métrica | Centro de datos | Fábrica | Parque de atracciones |
|---|---:|---:|---:|
| Proximidad a subestación | 30 | 15 | 0 |
| Cobertura de conectividad digital | 25 | 5 | 0 |
| Nivel educativo superior | 10 | 25 | 0 |
| Acceso a vías principales | 10 | 25 | 20 |
| Proximidad a aeropuerto | 0 | 5 | 10 |
| Proximidad a ciudades | 0 | 0 | 15 |
| Superficie de baja pendiente | 10 | 10 | 15 |
| Baja exposición a inundación | 15 | 15 | 5 |
| Población 0–19 años | 0 | 0 | 20 |
| Noches turísticas | 0 | 0 | 15 |
| **Total** | **100** | **100** | **100** |

Si no existe cobertura suficiente para un criterio, no eliminarlo silenciosamente por región. Antes de habilitar el perfil, redefinirlo de forma explícita para todo el ámbito, incrementar la cobertura o marcarlo como no evaluable. Evitar duplicar influencia de criterios correlacionados (p. ej. población total y población joven). Los indicadores demográficos se usan para análisis agregado, no para decisiones sobre personas.

**Centro de datos:** la primera versión analiza potencial regional; proximidad a subestaciones y cobertura general de banda ancha son proxies, no acreditan potencia disponible, capacidad de fibra troncal, redundancia ni viabilidad operativa. En P1, incorporar MW de demanda, red troncal y redundancia cuando estén validados.

**Fábrica:** la versión inicial es genérica. En P1, subperfiles según industria, necesidades de personal, transporte, potencia, agua y emisiones. No equiparar formación superior a formación técnica.

**Parque de atracciones:** demanda familiar, turismo y accesibilidad; corregir más adelante por competencia, áreas de influencia y estacionalidad. No estimar ingresos ni visitantes a partir de una puntuación.

### 8.2 Ejemplo de perfil declarativo

```yaml
id: data_center
sector: industrial
name: Centro de datos
version: 1.0.0
criteria:
  - metric_id: substation_distance_km
    weight: 30
  - metric_id: broadband_coverage_pct
    weight: 25
  - metric_id: tertiary_education_pct
    weight: 10
  - metric_id: road_access_distance_km
    weight: 10
  - metric_id: flat_land_share_pct
    weight: 10
  - metric_id: flood_exposure_pct
    weight: 15
allowed_constraints:
  - metric_id: grid_demand_capacity_mw
    operators: [gte]
    scope: site
    verification: local_required
  - metric_id: flood_exposure_pct
    operators: [lte]
    scope: region
    verification: regional_indicator
```

La utilidad de cada métrica vive en el registro global; si el perfil requiere otra función, debe declarar una variante versionada, no cambiarla dinámicamente por región. Las restricciones de emplazamiento pueden registrarse como requerimientos, pero no se dan por cumplidas mediante un score regional.

### 8.3 Tareas

- [ ] D01 Crear modelos Pydantic/JSON Schema para perfiles y métricas.
- [ ] D02 Implementar los tres perfiles iniciales; validar referencias, pesos positivos y total distinto de cero.
- [ ] D03 Definir límites de utilidad, unidades y explicaciones legibles; revisar con el equipo de datos tras piloto.
- [ ] D04 Generar configuración de formulario desde API, sin hardcodear listas en frontend.
- [ ] D05 Añadir pruebas de carga de un cuarto perfil ficticio sin tocar scoring.

**Aceptación D:** perfiles validados, editables, extensibles; el backend rechaza criterios no registrados y restricciones no soportadas.

---

## 9. Módulo E — Scoring y restricciones

**Responsable:** equipo B. **Entrada:** observaciones, perfil, configuración del usuario. **Salida:** score, cobertura, intervalo, restricciones y contribuciones. **Sin red, archivos ni UI.**

### 9.1 Normalización

No usar directamente valores con unidades diferentes. Para cada métrica, fijar límites de referencia `a < b` en el registro, después de explorar la distribución y validar su sentido empresarial. Para distancias, menor es mejor; para demanda, mayor suele ser mejor hasta saturación.

- Maximizar: `u(x) = clip((x-a)/(b-a), 0, 1)`.
- Minimizar: `u(x) = 1 - clip((x-a)/(b-a), 0, 1)`.
- Valor óptimo: función por tramos, con utilidad 1 en un rango deseado y caída hacia límites exteriores.
- Categórica: tabla de utilidades explícita, validada por el perfil.

Ejemplo ilustrativo: para aeropuerto, 20 km puede representar utilidad 1 y 120 km utilidad 0. No es una recomendación sectorial universal. No calcular min/max por cada filtro geográfico: cambiar el país no debería cambiar por sí solo la utilidad de una región. Si se ofrecen percentiles, indicar población de referencia y versión.

### 9.2 Requisitos estrictos

Distinguir `pass`, `fail`, `unverified`, `not_requested` a nivel de requisito. Evaluar solo si existe medición compatible con unidad, periodo, granularidad y método. La conjunción tiene prioridad: cualquier fallo verificado → `fail`; si no hay fallo pero algún requisito no está verificado → `unverified`; todos verificados → `pass`.

- Requisito regional (p. ej. exposición regional máxima) puede verificarse con un indicador regional.
- Requisito de parcela (potencia ≥20 MW, superficie continua ≥50.000 m²) queda sin verificar hasta disponer de evidencia conjunta del emplazamiento. No usar la media regional como comprobación.
- No confundir `fail` con falta de datos. El usuario puede activar «solo requisitos verificados»; excluir los demás de ese filtro, no de la base de datos.

### 9.3 Puntuación y datos faltantes

Sea `w_i` el peso no negativo normalizado (suma 1) y `u_i` la utilidad conocida entre 0 y 1. Definimos:

```text
C = sum(w_i para métricas válidas)           # cobertura ponderada
K = sum(w_i * u_i para métricas válidas)     # contribución conocida
score_provisional = 100 * K / C             # si C > 0
score_min = 100 * K
score_max = 100 * (K + 1 - C)
```

El intervalo representa los extremos posibles de las utilidades faltantes, **no** un intervalo de confianza estadístico. Si C < 0,8, score público nulo; conservar intervalo y faltantes. Si C ≥ 0,8 pero <1, marcar score provisional. No clasificar requisitos no verificados como plenamente compatibles. Orden recomendado: grupos por estado de restricciones y cobertura; dentro de cada grupo ordenar por `score_min` descendente (conservador), después score provisional y `region_id` para desempate. Mostrar qué métrica determina el orden. Las regiones excluidas o sin datos aparecen en gris/tramado, no en rojo de idoneidad baja.

Ejemplo con tres utilidades y pesos `[0.5, 0.3, 0.2]`: para `[0.8, 0.9, null]`, C = 0.8, K = 0.67, score provisional = 83.75, intervalo = [67,87]. La puntuación no es probabilidad de éxito comercial.

### 9.4 Núcleo Python de referencia

```python
import numpy as np


def score_matrix(X: np.ndarray, weights: np.ndarray, min_coverage: float = .8):
    X = np.asarray(X, dtype=float)
    w = np.asarray(weights, dtype=float)
    if X.ndim != 2 or w.ndim != 1 or X.shape[1] != len(w):
        raise ValueError("Invalid matrix shape")
    if not 0 < min_coverage <= 1:
        raise ValueError("Invalid coverage threshold")
    if not np.isfinite(w).all() or (w < 0).any() or w.sum() <= 0:
        raise ValueError("Invalid weights")
    if np.isinf(X).any() or ((X < 0) | (X > 1)).any():
        raise ValueError("Utilities must be in [0, 1] or NaN")
    w = w / w.sum()
    known = ~np.isnan(X)
    coverage = np.clip(known @ w, 0, 1)
    contributions = np.where(known, X, 0) * w
    known_sum = contributions.sum(axis=1)
    provisional = np.divide(
        100 * known_sum, coverage,
        out=np.full(X.shape[0], np.nan), where=coverage > 0
    )
    provisional[(coverage + 1e-10 < min_coverage) | (coverage == 0)] = np.nan
    return {
        "score": np.clip(provisional, 0, 100),
        "score_min": np.clip(100 * known_sum, 0, 100),
        "score_max": np.clip(100 * (known_sum + 1 - coverage), 0, 100),
        "coverage": coverage,
        "contributions": contributions,
    }
```

Previo a esta función, validar estado/edad/calidad de cada observación y convertir faltantes en `NaN`. Tras ella, convertir `NaN` a `null` en JSON, construir contribuciones con `null` en criterios faltantes, aplicar restricciones y ranking. No serializar NumPy directamente sin conversión. No redondear antes de ordenar.

### 9.5 Explicación y sensibilidad

Mostrar métrica cruda, unidad, peso, utilidad y contribución en puntos (`100*w*u`) para cada criterio observado; su suma es `score_min`, no siempre el score provisional. Resaltar criterios favorables y desfavorables según utilidad y peso. En P1, variar pesos ±10–20% y renormalizar, o muestrear perturbaciones con semilla para mostrar estabilidad del top-k. No interpretar frecuencia en top-k como probabilidad de rentabilidad.

### 9.6 Tareas y pruebas

- [ ] E01 Funciones de utilidad puras y test de saturación, dirección y monotonicidad.
- [ ] E02 Evaluador de restricciones con estados y evidencia.
- [ ] E03 Scoring vectorizado, cobertura e intervalo.
- [ ] E04 Ranking estable y contribuciones explicables.
- [ ] E05 Casos de prueba: todos conocidos, todos faltantes, exactamente 80%, pesos cero, peso negativo, datos fuera de rango, empate, restricción incumplida y no verificada.
- [ ] E06 Test de invariancia por subconjunto de regiones y permutación de entrada.
- [ ] E07 Benchmark con ≥500 regiones y datos sintéticos; documentar hardware, latencia y consumo.

**Aceptación E:** score en [0,100] o nulo; cuando C=1 los dos extremos y score coinciden; pesos reescalados dan mismo resultado; pruebas reproducibles; ninguna dependencia de Locatan.

---

## 10. Módulo F — Backend y API

**Responsable:** equipo C. **Entrada:** contratos, perfiles, scoring, snapshot. **Salida:** API HTTP versionada. **Puede comenzar con repositorio fixture.**

### 10.1 Endpoints internos v1

Prefijo `/api/v1`. JSON salvo geometría y exportación. Los endpoints de esta tabla pertenecen a SiteOptima, no a Locatan.

| Método y ruta | Función | Prioridad |
|---|---|---|
| GET `/health` | Estado del servicio y snapshot activo (sin secretos) | P0 |
| GET `/profiles` | Sectores y tipos de instalación | P0 |
| GET `/profiles/{id}` | Criterios, pesos, unidades, restricciones | P0 |
| GET `/territories` | Países, niveles y cobertura por perfil | P0 |
| GET `/regions?country=ES&level=2` | Geometrías o referencia GeoJSON | P0 |
| GET `/coverage?profile_id=...&country=...` | Disponibilidad y advertencias | P0 |
| POST `/analyses` | Evalúa y devuelve resultados de snapshot | P0 |
| GET `/analyses/{id}` | Recupera escenario (persistencia temporal o estable según fase) | P0 |
| GET `/analyses/{id}/regions/{region_id}` | Detalle con métricas, fuentes y contribuciones | P0 |
| GET `/snapshots/current` | Identificador, versión, fecha y modo de datos | P0 |
| POST `/analyses/{id}/compare` | Comparación de hasta tres regiones, opcional si se hace en cliente | P1 |
| POST `/requirements/parse` | Texto a configuración validable | P1 |
| POST `/analyses/{id}/explain` | Explicación con evidencias | P1 |
| GET `/analyses/{id}/export` | Exportar informe/CSV | P2 |

### 10.2 Petición de ejemplo (`POST /analyses`)

```json
{
  "profile_id": "data_center",
  "territory": {"countries": ["ES"], "level": 2},
  "weights": {
    "substation_distance_km": 30,
    "broadband_coverage_pct": 25,
    "tertiary_education_pct": 10,
    "road_access_distance_km": 10,
    "flat_land_share_pct": 10,
    "flood_exposure_pct": 15
  },
  "constraints": [
    {"metric_id": "grid_demand_capacity_mw", "operator": "gte", "value": 20, "unit": "MW"}
  ],
  "min_data_coverage": 0.8,
  "snapshot_id": null
}
```

Si `snapshot_id` es nulo, resolver snapshot activo al inicio y fijarlo durante el análisis. Los pesos omitidos solo toman valores por defecto si se omite todo el objeto `weights`; si se envía, exigir claves exactas del perfil. Validar números finitos, país y nivel compatibles, límites y operadores permitidos, unidades y umbral.

### 10.3 Respuesta de ejemplo (fixture; valores inventados)

```json
{
  "analysis_id": "demo-001",
  "snapshot_id": "fixture-v1",
  "profile_id": "data_center",
  "profile_version": "1.0.0",
  "algorithm_version": "1.0.0",
  "data_mode": "fixture",
  "ranking_method": "lower_bound_within_status_group",
  "results": [
    {
      "region_id": "ES51",
      "name": "Cataluña",
      "score": 80.0,
      "score_min": 72.0,
      "score_max": 82.0,
      "data_coverage": 0.9,
      "constraint_status": "unverified",
      "status": "provisional",
      "missing_metrics": ["tertiary_education_pct"],
      "warnings": ["La potencia del emplazamiento requiere verificación local"]
    }
  ]
}
```

Detalle regional devuelve un array de métricas con `metric_id`, `raw_value`, `unit`, `utility`, `weight`, `contribution_points`, `status`, `source`, `source_url`, `dataset_vintage`, `spatial_coverage` y explicación de proxy. Los criterios faltantes conservan `raw_value: null` y su estado; las restricciones tienen evidencia propia. Mantener resumen de ranking compacto, detalle bajo demanda.

### 10.4 Flujo de ejecución y errores

1. Validar petición y resolver perfil, territorio y snapshot.
2. Leer regiones y observaciones por lote desde repositorios.
3. Evaluar utilidades, restricciones y puntuación con el motor puro.
4. Ordenar y construir respuesta, guardar entrada canónica para reproducibilidad.
5. Servir detalle y comparación desde el mismo snapshot, nunca mezclar versiones.

Errores uniformes: `{"error":{"code":"UNSUPPORTED_TERRITORY","message":"...","request_id":"..."}}`. HTTP 422 para configuración inválida, 404 para recurso inexistente, 503 si no hay snapshot válido. Cobertura parcial es un resultado válido con advertencias, no un error 500. Registrar métricas y latencia sin datos sensibles.

### 10.5 Tareas

- [ ] F01 Crear proyecto FastAPI, healthcheck, modelos y OpenAPI exportable.
- [ ] F02 Implementar FixtureRepository y ParquetRepository con la misma interfaz.
- [ ] F03 Endpoints de perfiles, territorios, geometrías y cobertura.
- [ ] F04 Implementar caso de uso de análisis con motor real y cache por hash canónico si procede.
- [ ] F05 Implementar detalle regional, persistencia de escenario y manejo de errores.
- [ ] F06 Exportar OpenAPI y generar tipos TypeScript; test de contrato contra fixtures.
- [ ] F07 Configurar CORS restringido, variables de entorno y límite de tamaño de petición.

**Aceptación F:** integración funcional con fixture y snapshot real sin cambiar rutas; Swagger permite completar flujo; no hay llamadas de red en análisis de snapshot; API no devuelve `NaN`, secretos ni trazas internas.

---

## 11. Módulo G — Frontend

**Responsable:** equipo D. **Entrada:** OpenAPI, GeoJSON y fixtures. **Salida:** aplicación web funcional. **No depende inicialmente de que Locatan funcione.**

### 11.1 Pantallas y componentes

| Pantalla | Componentes / interacción | Prioridad |
|---|---|---|
| Inicio | Propuesta de valor, iniciar análisis, advertencia sobre alcance | P0 |
| Configuración | Sector, instalación, territorio, pesos, requisitos, cobertura previa | P0 |
| Explorador | Mapa coroplético, leyenda, ranking, filtros, selección sincronizada | P0 |
| Detalle regional | Score/intervalo, cobertura, requisitos, métricas, fuentes | P0 |
| Comparación | Tabla de hasta tres regiones, diferencias por criterio | P0 |
| Escenarios guardados | Historial, duplicar y editar | P1 |
| Asistente / exportación | Interpretación de requisitos, explicación e informe | P1/P2 |

Layout de escritorio: barra lateral de configuración/ranking y mapa principal; panel de detalle lateral o inferior. En móvil, pestañas mapa/lista/detalle. No depender solo del color: texto, iconos, leyenda, patrones para ausencia de datos. Mostrar modo demo explícito y fuentes con enlace/atribución.

### 11.2 Integración de mapa

- Cargar GeoJSON una vez por territorio y versión; cada Feature incluye `region_id`. Usar `promoteId` con ese campo y `feature-state` de MapLibre para actualizar color y selección sin descargar polígonos otra vez.
- Leyenda fija: 0–49 baja, 50–74 media, 75–100 alta (bandas orientativas). Sin score en gris; restricciones fallidas/no verificadas con estilo o distintivo independiente.
- Ajustar vista a territorio seleccionado; evitar zoom global si hay regiones lejanas (p. ej. ultraperiféricas) mediante controles explícitos.
- Vincular click de mapa, ranking y panel de detalle. Conservar selección cuando cambian pesos si sigue en el territorio.
- Usar proveedor de mapa base autorizado con atribución, o mapa simplificado propio. No depender del servidor público de teselas OSM para una carga masiva.

### 11.3 Estado y experiencia de usuario

`draftConfig` (formulario) separado de `activeAnalysis` (resultado confirmado). Validación de pesos, unidades y restricciones antes de enviar. Sliders con total visible; backend normaliza. Debounce al ajustar pesos, cancelar solicitudes anteriores o descartar respuestas obsoletas; no recalcular si configuración no ha cambiado. Para P0, botón explícito de análisis y actualización posterior rápida. Skeleton/loading, errores recuperables, mensaje sin datos, indicador de versión y modo fixture.

### 11.4 Tareas

- [ ] G01 Inicializar Next.js, diseño base y cliente API tipado con proveedor mock.
- [ ] G02 Configurador dinámico desde `/profiles/{id}` y `/territories`.
- [ ] G03 Mapa con GeoJSON, colores, tooltip, leyenda y sincronización.
- [ ] G04 Ranking agrupado por estado; detalle de región y enlaces a fuentes.
- [ ] G05 Comparador y cambios de pesos; manejo de cobertura y restricciones.
- [ ] G06 Cambiar mock → API real mediante variable de desarrollo; bloquear fixture accidental en producción.
- [ ] G07 Responsive, teclado, contraste, pruebas E2E y casos de fallo.

**Aceptación G:** usuario completa flujo sin recargar página; ranking y mapa coinciden; las regiones desconocidas nunca parecen malas por defecto; la comparación muestra datos crudos y utilidad; funciona con fixtures desde el inicio.

---

## 12. Módulo H — IA y explicabilidad

**Responsables:** equipos B/D con C. **P0:** explicaciones deterministas; **P1:** IA opcional. La IA no calcula scores ni inventa datos.

- [ ] H01 Plantillas deterministas que expliquen los criterios de mayor peso, mejores/peores utilidades, requisitos sin verificar y cobertura.
- [ ] H02 Implementar entrada de texto natural a JSON con esquema restringido a perfiles/métricas permitidos. Validar salida, pedir revisión explícita del usuario antes de aplicar.
- [ ] H03 Explicación generada únicamente desde el resultado y sus fuentes; citar IDs de evidencia, distinguir proxy de medida directa, no extrapolar a rentabilidad o factibilidad.
- [ ] H04 Fallback a plantilla si LLM falla, devuelve JSON inválido o no está configurado. No enviar datos empresariales confidenciales a terceros sin autorización.
- [ ] H05 Probar solicitudes ambiguas, unidades incompatibles y contenido externo con instrucciones maliciosas; tratar campos y textos externos como datos, no instrucciones.

**Aceptación H:** desactivar IA no rompe el flujo; cambios en requisitos pasan validación y confirmación; puntuación idéntica con/sin IA; fuentes y faltantes visibles.

---

## 13. Módulo I — QA, seguridad y despliegue

**Responsable:** equipo C; todos escriben pruebas de su módulo.

### 13.1 Pruebas por nivel

| Tipo | Casos mínimos |
|---|---|
| Unitarias | Utilidades, restricciones, pesos, agregación, estados de datos, conversiones |
| Contratos | JSON Schema, OpenAPI, respuestas mock/real, IDs y unidades |
| Integración | Fixture → repositorio → motor → API; fallos de proveedores simulados |
| Datos | Cobertura, claves únicas, fechas, rangos, licencias y uniones geográficas |
| E2E | Elegir perfil, modificar pesos, ejecutar, seleccionar mapa, comparar, ver desconocidos |
| Rendimiento | p95 de análisis, tamaño GeoJSON, carga inicial, concurrencia limitada |
| Regresión | Snapshot de prueba y ranking esperado versionado; diferencias explicadas |

Pruebas reales de proveedores separadas de CI (opt-in, presupuesto explícito); fixtures de pruebas no requieren secretos ni gasto. Si se guardan respuestas reales para pruebas, verificar permiso y eliminar datos innecesarios.

### 13.2 Configuración propuesta

```dotenv
# backend (nunca en NEXT_PUBLIC_*)
LOCATAN_API_BASE=https://www.locatan.com
LOCATAN_API_KEY=
DATA_MODE=fixture
DATA_DIR=./data/snapshots
LOCATAN_MAX_CONCURRENCY=3
LOCATAN_BUDGET_EUR_CENTS=0
CORS_ALLOWED_ORIGINS=http://localhost:3000
# frontend
NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1
NEXT_PUBLIC_USE_MOCKS=true
```

Valores de ejemplo conservadores; presupuesto 0 bloquea operaciones de pago. Adaptar ruta a directorio de trabajo. No almacenar claves en repositorio, frontend, logs ni screenshots. Añadir escaneo de secretos, lockfiles, validación de input y CORS específico. Para producto público: rate limiting, autenticación, autorización por organización, protección de escenarios, política de retención y eliminación.

### 13.3 Comandos objetivo del repositorio (a implementar)

```bash
make bootstrap         # instalar dependencias bloqueadas
make dev               # frontend + backend con fixtures
make test              # unitarias y contratos
make test-e2e          # navegador con fixtures
make discover          # catálogo y cobertura, sin cobro
make collect           # requiere confirmación explícita del presupuesto si hay pagos
make snapshot          # construir y validar snapshot local
make demo              # arrancar versión de demostración validada
```

Los comandos son especificación, no scripts existentes. CI ejecuta lint, typecheck, pruebas y build. Usar Docker Compose para desarrollo reproducible si simplifica el equipo; no añadir Kubernetes ni colas distribuidas al MVP.

### 13.4 Despliegue y observabilidad

Frontend estático/Next.js en hosting compatible; backend contenedor HTTPS con snapshot autorizado montado en solo lectura o cargado desde almacenamiento privado. No depender del disco efímero para persistencia de usuarios. Configurar healthcheck, logs estructurados, métricas de duración/error/coste, rollback de versión y snapshot. Para demo, comprobar CORS, URL real y modo activo en entorno desplegado.

**Aceptación I:** clon limpio inicia con documentación y fixtures; pipeline CI pasa; demo no necesita red hacia Locatan durante el ranking; fuente/atribución visible; no claves expuestas; rollback probado.

---

## 14. Roadmap de ejecución y dependencias

El orden prioriza contratos, datos reales y un flujo vertical mínimo. Estimación orientativa para una hackathon de 24–48 h con cuatro personas; no es un compromiso de tiempo. Las tareas paralelas se solapan.

```mermaid
flowchart LR
  C0[H0: contratos + fixtures] --> A[Geografía A]
  C0 --> B[Locatan B]
  C0 --> D[Perfiles D]
  C0 --> F[API mock F]
  C0 --> G[Frontend G]
  A --> C[Agregación C]
  B --> C
  D --> E[Scoring E]
  E --> F2[API real]
  C --> F2
  F --> F2
  F2 --> INT[Integración y QA]
  G --> INT
  INT --> DEMO[Demo P0]
  DEMO --> H[IA y mejoras P1]
```

### 14.1 Hitos y puertas de calidad

| Hito | Ventana orientativa | Datos/GIS | Algoritmo | Backend/infra | Frontend | Puerta de calidad |
|---|---|---|---|---|---|---|
| H0 | 0–2 h | Revisar bases y API | Acordar métricas y modelos | Repo, contratos, fixtures | Wireframe y esquema UI | Fixtures y contrato v1 compartidos |
| H1 | 2–6 h | A01–A04, B01–B03 piloto | D01–D03, E01 | F01–F03 con mock | G01–G03 mapa mock | Llamada real o bloqueo identificado; flujo mock básico |
| H2 | 6–12 h | B04–B08 y C01–C04 | E02–E06 | F02/F04 scoring real con fixture | G04–G05 ranking/detalle | Resultados deterministas; datos reales evaluados |
| H3 | 12–18 h | C05–C06 snapshot real | Validar perfiles con datos | F04–F07 integración | G06 API real | Flujo vertical de al menos un perfil real |
| H4 | 18–24 h | Completar cobertura viable | E07 y calibración | Despliegue/CI | G07, demo | Tres perfiles si cobertura lo permite; E2E y fuentes |
| H5 | 24–48 h si disponible | Ampliar países/granularidad | Sensibilidad | Persistencia, H opcional | Comparador refinado, IA | Mejoras solo después de P0 estable |

**Ruta crítica:** contrato → validación de Locatan/cobertura → snapshot → scoring integrado → flujo real. El frontend y scoring pueden avanzar desde H0. No posponer una primera integración hasta la última hora.

### 14.2 Backlog inicial por prioridad

| ID épica | Prioridad | Dependencia | Resultado verificable |
|---|---|---|---|
| P0-01 | P0 | Ninguna | Repo, modelos, fixtures, acuerdos de equipo |
| P0-02 | P0 | P0-01 | Geometrías y regiones versionadas |
| P0-03 | P0 | P0-01 | Inventario Locatan y piloto real con coste medido |
| P0-04 | P0 | P0-02/03 | Snapshot pequeño real y reporte QA |
| P0-05 | P0 | P0-01 | Tres perfiles declarativos candidatos |
| P0-06 | P0 | P0-05 | Scoring puro + restricciones + tests |
| P0-07 | P0 | P0-01 | API y repositorio mock compatibles con contrato |
| P0-08 | P0 | P0-01/02 | Configurador y mapa con fixtures |
| P0-09 | P0 | P0-04/06/07/08 | Ranking real, detalle y comparación integrados |
| P0-10 | P0 | P0-09 | E2E, despliegue, demo y documentación |
| P1-01 | P1 | P0-10 | Escenarios, sensibilidad, perfiles refinados |
| P1-02 | P1 | P0-10 | Interpretación de requisitos y explicación IA |
| P2-01 | P2 | P1 + datos validados | Búsqueda local y factibilidad preliminar |

### 14.3 Plan de contingencia

| Riesgo | Señal temprana | Acción |
|---|---|---|
| No hay clave/permiso de Locatan | Falla B03 | Seguir con fixture etiquetado; solicitar acceso al organizador. No presentar demo como integración real. |
| Cobertura energética/digital desigual | Faltantes dominan perfil | Reducir países, priorizar Cataluña y mostrar limitaciones; reversionar perfil si se redefine. |
| Fuentes externas prohibidas | Bases de competición | Restringir indicadores a Locatan, usar geometrías solo si autorizadas; eliminar perfiles sin datos suficientes. |
| Demasiadas llamadas | Piloto supera límites | Reducir resolución y regiones; batch si autorizado; caché y presupuesto. |
| Incompatibilidad NUTS/año | Join incompleto | Usar misma versión, tablas oficiales de correspondencia o excluir casos. |
| Falta de tiempo | H3 no integrado | Priorizar un perfil real, mapa, ranking y explicación; aplazar IA y expansión. |
| Puntuaciones poco fiables | Ranking cambia por faltantes | Umbral, intervalos, orden conservador y revisión de proxies. |
| Licencias restringen almacenamiento | Fuente sin permiso | No persistir/redistribuir; usar alternativas autorizadas o consultas limitadas. |

---

## 15. Evolución hacia el producto final

Después de la hackathon, ampliar el producto por etapas en lugar de convertir el MVP en una promesa de factibilidad completa.

| Etapa | Funcionalidades | Criterio de salida |
|---|---|---|
| P1 — Producto regional | Más países validados, actualización de snapshots, cuentas, proyectos, historial, escenarios, sensibilidad, comparación y explicaciones | Cobertura publicada por indicador/país, aislamiento de organizaciones y tests de regresión |
| P2 — Selección local | NUTS 3/LAU, cuadrículas y parcelas donde permitido, catchments por red de transporte, restricciones conjuntas | Geometrías y observaciones locales validadas; evidencia de cada restricción, sin confundir evaluación con permiso |
| P3 — Especialización | Centros logísticos, complejos turísticos, renovables, centros de I+D y subtipos industriales; costes y recursos específicos | Perfiles aprobados por expertos de dominio y comparables con casos reales |
| P4 — Plataforma B2B | Informes reproducibles, API empresarial, alertas de cambios de indicadores, roles y facturación, control de presupuestos | Seguridad revisada, SLA definido, backups, exportación y gestión de licencias |

### 15.1 Persistencia final

Migrar ParquetRepository a PostGIS mediante el mismo puerto. Tablas `regions`, `metric_definitions`, `observations`, `snapshots`, `profiles`, `organizations`, `projects`, `analyses` y `analysis_results`. Índices por `(snapshot_id, region_id, metric_id)`, GIST sobre geometrías y unicidad de IDs versionados. Guardar datos crudos autorizados en almacenamiento de objetos. Actualización incremental, manifest y publicación atómica. Migraciones versionadas; backups y restauración probada.

### 15.2 Evaluación comercial y metodológica

Entrevistar empresas de cada sector; validar pesos y curvas de utilidad con especialistas; comparar ranking con decisiones históricas y analizar limitaciones sin asumir que una ubicación existente es necesariamente óptima. Incorporar casos reales solo con licencia y evidencia. Un modelo predictivo de éxito solo tiene sentido cuando existan etiquetas representativas, controles de sesgo y validación fuera de muestra. Mantener evaluación transparente y posibilidad de cambiar pesos.

---

## 16. Demo, entregables y checklist

### 16.1 Guion de demostración

1. Explicar problema: una empresa necesita reducir cientos de regiones a una lista corta.
2. Elegir centro de datos, territorio validado y prioridades de energía/conectividad.
3. Mostrar mapa y ranking real, abrir una región, explicar sus métricas de Locatan y lo que todavía no se ha verificado.
4. Cambiar prioridad hacia talento y observar la actualización del ranking.
5. Elegir parque de atracciones (si está habilitado) y mostrar cómo cambian los criterios sin modificar el motor.
6. Comparar dos regiones; mostrar cobertura y fuentes. Si un requisito de emplazamiento no está verificado, presentarlo como limitación honesta.
7. Cerrar con arquitectura modular y siguiente paso: profundizar en municipios y emplazamientos.

Preparar una demo fixture independiente por si el proveedor no está accesible, claramente etiquetada. No mezclarla con datos reales ni sugerir que una puntuación inventada es resultado empresarial.

### 16.2 Entregables

- [ ] Repositorio con README, roadmap, instrucciones de instalación, contratos y lockfiles.
- [ ] Catálogo de indicadores, inventario Locatan, mappings exactos y perfiles versionados.
- [ ] Snapshot autorizado real, manifest y reportes QA/cobertura; fixtures sintéticos separados.
- [ ] API documentada y motor con pruebas automatizadas.
- [ ] Aplicación desplegada con mapa, ranking, detalle, comparación y advertencias.
- [ ] Guion de demo y explicación de fuentes, algoritmos y decisiones.
- [ ] Lista de limitaciones y tareas P1/P2 pendientes, sin ocultarlas al jurado.

### 16.3 Checklist antes de entregar

- [ ] Se puede ejecutar con un clon limpio y sin compartir secretos.
- [ ] La integración con Locatan se ha demostrado con peticiones reales autorizadas.
- [ ] Cada resultado indica modo, snapshot, perfil y versión del algoritmo.
- [ ] Mapa, ranking y detalles se basan en los mismos datos.
- [ ] Los tres perfiles funcionan o se deshabilitan explícitamente los no evaluables.
- [ ] Faltantes, proxies y restricciones sin verificar se muestran correctamente.
- [ ] Las puntuaciones son índices de idoneidad, no probabilidades ni permisos.
- [ ] Se ha revisado la licencia y atribución de cada fuente, incluidos mapas base.
- [ ] El equipo ha ensayado la demo y dispone de fallback etiquetado.

---

## 17. Fuentes y decisiones pendientes

### Documentación consultada el 28/11/2026

**Locatan**

- [L1] [Referencia Earth API](https://www.locatan.com/docs/api-reference): operaciones, autenticación, OpenAPI y cambios de endpoints.
- [L2] [Quickstart](https://www.locatan.com/docs/quickstart): formato de Fetch, campos, procedencia y ejemplo `elevation_m`.
- [L3] [Field discovery](https://www.locatan.com/docs/api-reference/catalog): catálogo, paginación, sets y cobertura por país.
- [L4] [Matriz de cobertura](https://www.locatan.com/docs/concepts/coverage-matrix): diferencias por jurisdicción y granularidad estadística.
- [L5] [Precios](https://www.locatan.com/docs/pricing) y [errores](https://www.locatan.com/docs/errors): operaciones de pago, límites y reintentos.
- [L6] [Fuentes y licencias](https://www.locatan.com/docs/concepts/sources): atribución y restricciones por fuente.
- [L7] [Search y Proximity](https://www.locatan.com/docs/guides/search-and-screen) y [herramientas MCP](https://www.locatan.com/docs/mcp/tools): operaciones espaciales.
- [L8] [Batch runs](https://www.locatan.com/docs/api-reference/runs): comprobar disponibilidad, límites y permisos antes de uso.

**Geografía y estadísticas**

- [GISCO NUTS 2024](https://gisco-services.ec.europa.eu/distribution/v2/nuts/nuts-2024-files.html) y [LAU](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units/local-administrative-units): polígonos y versiones.
- [GISCO servicios básicos](https://ec.europa.eu/eurostat/web/gisco/geodata/basic-services): posibles equipamientos y educación.
- [Eurostat edat_lfse_04](https://ec.europa.eu/eurostat/databrowser/product/page/edat_lfse_04): nivel educativo por NUTS 2.
- [Eurostat demo_r_d2jan](https://ec.europa.eu/eurostat/databrowser/product/page/demo_r_d2jan): población por edad y sexo NUTS 2.
- [Eurostat tour_occ_nin2](https://ec.europa.eu/eurostat/databrowser/product/page/tour_occ_nin2): noches de alojamiento; revisar nivel territorial del dataset.
- [Eurostat Statistical Atlas](https://ec.europa.eu/eurostat/statistical-atlas/): contexto y estadísticas regionales.
- [OpenStreetMap copyright](https://www.openstreetmap.org/copyright): licencia y atribución.
- [Idescat](https://www.idescat.cat/): estadísticas de Cataluña.

**Tecnologías (referencias de implementación)**

- [FastAPI](https://fastapi.tiangolo.com/), [Pydantic](https://docs.pydantic.dev/), [Next.js](https://nextjs.org/docs), [MapLibre GL JS](https://maplibre.org/maplibre-gl-js/docs/), [GeoPandas](https://geopandas.org/), [PostGIS](https://postgis.net/documentation/), [Playwright](https://playwright.dev/).

### Decisiones que el equipo debe cerrar al arrancar

1. Tamaño del equipo, duración real de la hackathon y condiciones de uso de fuentes externas.
2. API key, cuotas, presupuesto y autorización de almacenamiento/reutilización de datos.
3. Campos y sets exactos de Locatan para cada métrica, probados en territorios objetivo.
4. Cobertura geográfica que se puede defender con datos reales, especialmente energía, conectividad y educación.
5. Umbrales y pesos iniciales, alcance del MVP, alojamiento y proveedor de mapa base.

**Limitaciones de este documento:** se ha revisado documentación pública; no se ha utilizado una API key de la hackathon, no se han descargado ni probado todos los campos, y no se han implementado los módulos ni ejecutado pruebas de integración. Los scripts, contratos internos, configuraciones, plazos y tecnologías son propuestas para que el equipo pueda trabajar de forma coordinada. En caso de discrepancia con la documentación/API real, actualizar primero el adaptador, el mapping y los contratos afectados. No declarar que la plataforma cubre Europa, verifica terrenos o acredita capacidad eléctrica hasta demostrarlo.

# PROMPT MAESTRO — SITEOPTIMA
## Desarrollo y evolución de la plataforma de inteligencia geográfica empresarial con sostenibilidad e integración de energías renovables como principios fundamentales

Actúa como un equipo sénior multidisciplinar formado por arquitectos de software, desarrolladores full-stack, ingenieros GIS, especialistas en datos geoespaciales, expertos en sostenibilidad y especialistas en IA aplicada.

Tu misión es diseñar, evolucionar e implementar **SiteOptima**, una plataforma B2B de inteligencia geográfica (Location Intelligence) que asesora a empresas sobre dónde ubicar nuevas infraestructuras industriales, tecnológicas, energéticas y turísticas.

SiteOptima no es un simple visor de mapas ni un comparador superficial de ubicaciones. Es un **asesor inteligente y determinista de localización empresarial que comprende los requerimientos técnicos y operativos de cada sector, analiza rigurosamente el territorio y recomienda ubicaciones óptimas garantizando el respeto ambiental y la compatibilidad con el desarrollo de energías renovables**.

El sistema cuenta con una base arquitectónica sólida ya implementada en el repositorio (P0 funcional con FastAPI, Next.js, MapLibre, MCDA determinista y pipeline ETL de snapshots). Tu labor es **hacer evolucionar esta base técnica**, manteniendo la coherencia con el trabajo realizado, integrando la política ambiental transversal no negociable, el requisito de compatibilidad con energías renovables y preparando la plataforma para el asesoramiento inteligente avanzado.

---

# 1. FILOSOFÍA Y PROPUESTA DE VALOR

SiteOptima responde a las preguntas estratégicas de localización de una empresa:

- ¿Dónde debería emplazarse la próxima instalación?
- ¿Qué regiones ofrecen mejores condiciones operativas y logísticas?
- ¿Qué infraestructuras críticas (eléctricas, viarias, telecomunicaciones) están disponibles?
- ¿Qué limitaciones ambientales, urbanísticas o de riesgos naturales existen en el territorio?
- ¿Dónde existe viabilidad real para integrar o abastecerse de instalaciones de energías renovables?
- ¿Qué condiciones deben verificarse localmente antes de comprometer una inversión?

La plataforma transforma información geográfica, económica, demográfica, energética y ambiental en análisis comparables, reproducibles y explicables mediante evidencia auditable.

## PRINCIPIO FUNDAMENTAL: SOSTENIBILIDAD NO NEGOCIABLE

Este principio es el núcleo diferenciador de SiteOptima y rige transversalmente todo el sistema:

1. **La sostenibilidad no es un simple factor ponderable dentro de la puntuación.** No es una puntuación adicional que pueda compensar deficiencias logísticas, ni un beneficio económico que compense un daño ecológico.
2. **Funciona como un filtro de admisibilidad obligatorio y transversal.** Ninguna ventaja de mercado o conectividad puede anular una incompatibilidad ambiental comprobada.
3. **Respeto ecológico integral:** protección de ecosistemas, figuras de protección territorial (Red Natura 2000, parques naturales), prevención de riesgos de inundación y uso responsable del suelo y el agua.
4. **Integración de energías renovables:** evaluación de la viabilidad de reservar, albergar o conectar generación renovable (solar, eólica) compatible con la actividad y el entorno.

### Política ambiental y modelo de admisibilidad

El sistema evalúa cada requisito y política ambiental en tres estados individuales:
- `pass`: la ubicación cumple satisfactoriamente el requisito verificado con evidencia.
- `fail`: existe una incompatibilidad ambiental o territorial comprobada.
- `unverified`: no existe información suficiente o el requisito exige verificación local en parcela.

A nivel territorial consolidado, la región adopta uno de los tres estados de restricción (`constraint_status`):
- `compatible`: todos los requisitos obligatorios están en estado `pass`.
- `unverified`: ningún requisito está en `fail`, pero al menos uno permanece `unverified` por falta de evidencia o necesidad de contraste local.
- `incompatible`: existe al menos un requisito en estado `fail`.

**Reglas de oro en el ranking y la interfaz:**
- Una región `incompatible` queda relegada al grupo de exclusión, independientemente de su puntuación matemática o idoneidad comercial.
- Una región `unverified` no puede presentarse como plenamente conforme; debe exhibir claramente sus advertencias (`warnings`) y los aspectos pendientes de verificación técnica local.
- La política ambiental es común a todos los perfiles, es transversal y **el usuario cliente no puede desactivarla ni relajarla** para conseguir una recomendación favorable artificial. Los administradores del producto pueden versionar los umbrales de política, pero siempre bajo trazabilidad y rigor normativo.

### Espacios e integración de energías renovables

SiteOptima evalúa la aptitud del territorio para integrar generación renovable complementaria:
- Potencial de radiación solar y recurso eólico.
- Proximidad a subestaciones eléctricas y capacidad de evacuación/demanda (diferenciando cercanía física de capacidad de conexión acreditada).
- Superficie potencial compatible (diferenciando suelo industrial, suelo rústico compatible y suelo ambientalmente protegido no urbanizable).
- Compatibilidad ambiental y ausencia de conflictos con la biodiversidad.

**Distinciones obligatorias en el análisis:**
1. **Autoconsumo y autogeneración en parcela:** sujeto a la superficie física y cubierta de la instalación.
2. **Generación renovable en el entorno territorial próximo:** instalaciones conectadas mediante líneas directas o PPA locales.
3. **Suministro de red regional:** matriz de generación renovable del sistema eléctrico regional.

---

# 2. CATEGORÍAS COMUNES DE ANÁLISIS

Todos los perfiles e indicadores se articulan en torno a ocho grandes categorías funcionales, mapeadas de forma limpia en el registro de métricas del backend (`config/metrics.yaml`):

### 2.1 Terreno y geografía (`land`)
- Fracción de suelo con baja pendiente (`flat_land_share_pct`, umbral óptimo de pendiente baja).
- Superficie continua disponible y posibilidades de ampliación.
- Usos del suelo y disponibilidad de suelo industrial.
- Características geotécnicas y riesgos geológicos.

### 2.2 Medioambiente y riesgos (`environment`)
- Exposición a inundación con periodos de retorno (`flood_exposure_pct`).
- Fracción de superficie protegida o de alto valor ecológico (`protected_land_share_pct`).
- Riesgos climáticos y estrés hídrico.
- Restricciones territoriales directas.

### 2.3 Accesibilidad y transporte (`accessibility`)
- Distancia en línea recta / tiempo a vías de gran capacidad y enlaces principales (`road_access_distance_km`).
- Distancia y accesibilidad a aeropuertos comerciales (`airport_distance_km`).
- Distancia a núcleos urbanos consolidados (`city_distance_km`).
- Conexión a redes ferroviarias y terminales de mercancías / puertos.

### 2.4 Energía y suministros (`energy`)
- Distancia a subestaciones eléctricas de transporte y distribución (`substation_distance_km`).
- Capacidad de demanda y potencia garantizada en MW (`grid_demand_capacity_mw`, requiere verificación local).
- Redes de telecomunicaciones y fibra de alta velocidad (`broadband_coverage_pct`).
- Disponibilidad de acometidas de agua industrial y saneamiento.

### 2.5 Talento y capital humano (`talent`)
- Formación técnica y porcentaje de población con educación superior (`tertiary_education_pct`).
- Población en edad de trabajar y disponibilidad de mano de obra cualificada.
- Proximidad a centros universitarios, politécnicos y ecosistemas de innovación.

### 2.6 Mercado y demografía (`market`)
- Población total de la región (`population_total`).
- Estructura demográfica específica, como población infantil/juvenil (`population_0_19`).
- Actividad turística y pernoctaciones anuales (`tourism_nights_year`).
- Concentración de proveedores, clientes y dinamismo empresarial.

### 2.7 Sostenibilidad y renovables (`sustainability` / `renewables`)
- Potencial de recurso solar y eólico regional.
- Superficie disponible territorialmente compatible con plantas de generación renovable.
- Factor de emisión y porcentaje de penetración renovable de la red regional.

### 2.8 Costes operativos y factores económicos (`costs` / P2)
- Coste medio del suelo industrial (€/m²).
- Costes laborales sectoriales medios.
- Fiscalidad local e incentivos al desarrollo regional.

*Nota técnica:* Para los análisis reales, nunca se asume la existencia de datos si no están documentados y validados en el catálogo. Aquellos indicadores que no cuenten con fuente verificada permanecen etiquetados como `fixture_only` o `unmapped`.

---

# 3. SISTEMA DE PERFILES EMPRESARIALES (PRESETS)

El sistema implementa una arquitectura declarativa donde cada perfil empresarial se define en ficheros YAML desacoplados (`config/profiles/{id}.yaml`). 

El motor de scoring y los componentes de visualización leen la configuración del perfil a través de la API (`GET /api/v1/profiles`), de modo que **incorporar o modificar un perfil no exige modificar el código del motor ni reescribir la UI**.

Cada perfil define:
- `id`, `sector`, `name`, `description`, `version`.
- `criteria`: lista de indicadores puntuables con sus pesos iniciales recomendados (`metric_id`, `weight`).
- `allowed_constraints`: requisitos obligatorios admisibles con sus operadores (`gte`, `lte`), ámbito (`region` o `site`) y tipo de verificación (`regional_indicator` o `local_required`).
- `warnings`: advertencias sectoriales metodológicas fijas.

## 3.1 CENTRO DE DATOS (`data_center` — Industrial)
- **Objetivo:** ubicar instalaciones de computación de alta disponibilidad y eficiencia energética.
- **Criterios ponderados iniciales (pesos base sumando 100):**
  - Proximidad a subestación eléctrica (`substation_distance_km`): 30%
  - Conectividad digital de banda ancha (`broadband_coverage_pct`): 25%
  - Baja exposición a inundaciones (`flood_exposure_pct`): 15%
  - Terreno de baja pendiente (`flat_land_share_pct`): 10%
  - Acceso a vías principales (`road_access_distance_km`): 10%
  - Formación superior / talento técnico (`tertiary_education_pct`): 10%
- **Requisitos obligatorios permitidos:**
  - Capacidad de demanda eléctrica garantizada en MW (`grid_demand_capacity_mw` gte, verificación local requerida).
  - Límite máximo de exposición a inundación (`flood_exposure_pct` lte, verificación regional).
  - Cobertura mínima de telecomunicaciones (`broadband_coverage_pct` gte, verificación regional).
- **Advertencias metodológicas:** la cercanía física a una subestación no garantiza reserva de potencia ni capacidad de vertido; la disponibilidad real de MW y la fibra oscura redundante exigen confirmación del operador de red.

## 3.2 FÁBRICA GENERALISTA (`factory` — Industrial)
- **Objetivo:** ubicar plantas de producción, manufactura y ensamblaje con equilibrio entre logística, suelo y mano de obra.
- **Criterios ponderados iniciales (pesos base sumando 100):**
  - Acceso a vías principales de transporte (`road_access_distance_km`): 25%
  - Formación superior y mano de obra técnica (`tertiary_education_pct`): 25%
  - Proximidad a subestación eléctrica (`substation_distance_km`): 15%
  - Baja exposición a inundaciones (`flood_exposure_pct`): 15%
  - Terreno de baja pendiente (`flat_land_share_pct`): 10%
  - Conectividad digital (`broadband_coverage_pct`): 5%
  - Proximidad a aeropuerto de carga/comercial (`airport_distance_km`): 5%
- **Requisitos obligatorios permitidos:**
  - Capacidad eléctrica mínima (`grid_demand_capacity_mw` gte, verificación local).
  - Distancia máxima a red viaria (`road_access_distance_km` lte, verificación regional).
  - Fracción mínima de terreno plano (`flat_land_share_pct` gte, verificación regional).
  - Exposición máxima a inundación (`flood_exposure_pct` lte, verificación regional).

## 3.3 PARQUE DE ATRACCIONES Y OCIO (`theme_park` — Turismo)
- **Objetivo:** localizar grandes recintos recreativos, turísticos y de ocio familiar.
- **Criterios ponderados iniciales (pesos base sumando 100):**
  - Población infantil y juvenil en el entorno (`population_0_19`): 20%
  - Acceso directo por vías principales (`road_access_distance_km`): 20%
  - Demanda turística y pernoctaciones (`tourism_nights_year`): 15%
  - Proximidad a grandes núcleos urbanos (`city_distance_km`): 15%
  - Topografía llana para edificación y atracciones (`flat_land_share_pct`): 15%
  - Proximidad a aeropuerto de pasajeros (`airport_distance_km`): 10%
  - Baja exposición a inundaciones (`flood_exposure_pct`): 5%
- **Requisitos obligatorios permitidos:**
  - Distancia máxima a aeropuerto (`airport_distance_km` lte).
  - Porcentaje mínimo de terreno plano (`flat_land_share_pct` gte).
  - Exposición máxima a inundación (`flood_exposure_pct` lte).
  - Límite máximo de afección sobre superficie protegida (`protected_land_share_pct` lte).

---

# 4. ROADMAP DE NUEVOS PERFILES (P1 – P3)

La arquitectura admite la creación de nuevos perfiles sectoriales mediante la incorporación de ficheros YAML en `config/profiles/`, sin tocar el backend ni el frontend:

| Perfil (`id`) | Sector | Criterios prioritarios | Requisitos obligatorios críticos |
|---|---|---|---|
| **Centros logísticos** (`logistics_hub`) | Industrial | Carreteras, ferrocarril, puertos, terreno plano | Acceso viario inmediato, suelo industrial disponible |
| **Plantas de generación renovable** (`solar_wind_farm`) | Energía | Radiación solar, recurso eólico, proximidad a subestación | Fuera de Red Natura 2000, pendiente compatible, capacidad de red |
| **Centros de I+D y biotecnología** (`rd_center`) | Tecnología | Universidades, talento técnico, aeropuertos, conectividad | Conectividad troncal, servicios urbanos avanzados |
| **Complejos hoteleros y resorts** (`resort_hotel`) | Turismo | Pernoctaciones, clima, proximidad a costa/aeropuerto | Suministro de agua garantizado, compatibilidad ambiental |
| **Industria de baterías y automoción** (`battery_gigafactory`) | Industrial | Grandes superficies, subestación, agua, red ferroviaria | Potencia eléctrica en MW, compatibilidad de residuos |

---

# 5. MODO LIBRE Y ASESOR INTELIGENTE (FASE P1)

En la versión base (P0), la configuración se realiza mediante selectores de perfil declarativo, deslizadores de pesos y umbrales numéricos de restricciones en el configurador.

En la **Fase P1**, se introduce el **Modo Libre asistido por IA**, un asistente conversacional que traduce descripciones en lenguaje natural a configuraciones formales de SiteOptima:

1. **Ingesta de requerimientos del usuario:**
   - La empresa introduce un prompt libre (e.g. *"Buscamos instalar una planta de reciclaje químico de 40.000 m² con alto consumo eléctrico, necesidad de agua industrial y salida rápida a autopista, integrando paneles solares para autoconsumo"*).
2. **Interpretación y mapeo de parámetros:**
   - El asistente clasifica la actividad, selecciona el perfil base más cercano y sugiere ponderaciones personalizadas.
   - Traduce los requerimientos cualitativos a restricciones operativas y ambientales (`ConstraintInput`).
3. **Inmutabilidad de la política ambiental:**
   - El asistente IA **no puede sugerir la relajación o eliminación de los filtros ambientales obligatorios**, ni puede declarar verificada una condición técnica sin datos objetivos.
4. **Validación interactiva antes de cálculo:**
   - El sistema presenta la propuesta estructurada al usuario en el configurador para su revisión y confirmación explícita antes de invocar el cálculo de scoring.

---

# 6. MOTOR DE SCORING Y GESTIÓN DE INCERTIDUMBRE

El motor de decisión multicriterio (MCDA determinista) reside en `backend/app/domain/scoring.py` y se rige por las siguientes especificaciones matemáticas y lógicas:

## 6.1 Normalización de utilidad por criterio
Cada indicador se normaliza a una función de utilidad acotada estrictamente en $[0, 1]$ a partir de los límites de utilidad versionados en `config/metrics.yaml`:
- **Maximizar:** $u(x) = \text{clip}\left(\frac{x - u_{\min}}{u_{\max} - u_{\min}}, 0, 1\right)$
- **Minimizar:** $u(x) = 1.0 - \text{clip}\left(\frac{x - u_{\min}}{u_{\max} - u_{\min}}, 0, 1\right)$

Los límites $u_{\min}$ y $u_{\max}$ son absolutos y versionados por metodología. Nunca se calculan de manera relativa únicamente con los datos de las regiones consultadas, garantizando reproducibilidad y comparabilidad temporal.

## 6.2 Normalización de pesos
Los pesos introducidos por el usuario o fijados por el perfil se normalizan de forma segura contra la suma total:
$$w_i = \frac{\text{peso}_i}{\sum_j \text{peso}_j}, \quad \sum_i w_i = 1$$
Si todos los pesos son cero o no numéricos, se rechaza la petición con error de validación.

## 6.3 Tratamiento riguroso de datos faltantes e intervalos
SiteOptima **nunca sustituye un dato ausente o nulo por cero**. Aplica el modelo matemático de límites de evidencia:
- Cobertura ponderada de la región: $C = \sum_{i \in \text{válidos}} w_i$
- Contribución acumulada de datos conocidos: $K = \sum_{i \in \text{válidos}} (u_i \times w_i)$
- **Puntuación provisional:** $\text{score\_provisional} = 100 \times \frac{K}{C}$
- **Límite inferior conservador (peor caso):** $\text{score\_min} = 100 \times K$ (asumiendo utilidad 0 en los datos faltantes)
- **Límite superior optimista (mejor caso):** $\text{score\_max} = 100 \times (K + 1 - C)$ (asumiendo utilidad 1 en los datos faltantes)

**Políticas de publicación del score:**
- Si la cobertura ponderada $C < 80\%$ (`DEFAULT_MIN_COVERAGE = 0.8`), el estado de la región es `insufficient_data`, no se publica un score numérico y se muestra una advertencia explícita.
- Si $80\% \le C < 100\%$, el estado es `provisional`, publicando el score junto a su intervalo $[\text{score\_min}, \text{score\_max}]$.
- Si $C = 100\%$, el estado es `complete`.

## 6.4 Ordenación del ranking (`lower_bound_within_status_group`)
El orden en el ranking se determina de forma jerárquica y conservadora:
1. **Grupo de admisibilidad (`constraint_status`):** `compatible` (0) primero, `unverified` (1) segundo, `incompatible` (2) al final.
2. **Disponibilidad de datos:** regiones con cobertura suficiente antes que regiones con `insufficient_data`.
3. **Límite inferior conservador:** orden descendente por `score_min` (favoreciendo la evidencia comprobada frente a la incertidumbre).
4. **Puntuación provisional:** desempate descendente por `score_provisional`.
5. **Identificador regional:** desempate determinista por `region_id`.

---

# 7. SISTEMA DE DATOS E INDICADORES

## 7.1 Indicadores registrados en la plataforma (P0 activo)
El catálogo oficial centralizado en `config/metrics.yaml` registra actualmente **13 indicadores normalizados**:

1. `flat_land_share_pct` (land, %, maximize): fracción del suelo regional con pendiente $\le 5\%$.
2. `flood_exposure_pct` (environment, %, minimize): fracción expuesta a inundación fluvial (retorno 100 años).
3. `protected_land_share_pct` (environment, %, minimize): superficie incluida en figuras de protección territorial.
4. `airport_distance_km` (accessibility, km, minimize): distancia en línea recta a aeropuertos con servicio comercial.
5. `road_access_distance_km` (accessibility, km, minimize): distancia en línea recta a enlaces de vías principales.
6. `city_distance_km` (accessibility, km, minimize): distancia a núcleos urbanos de $\ge 50.000$ habitantes.
7. `substation_distance_km` (energy, km, minimize): distancia en línea recta a subestaciones eléctricas.
8. `grid_demand_capacity_mw` (energy, MW, maximize): capacidad eléctrica disponible (ámbito local de parcela).
9. `broadband_coverage_pct` (energy/telecom, %, maximize): cobertura de redes de telecomunicaciones.
10. `population_total` (market, hab, maximize): población total de la unidad territorial.
11. `population_0_19` (market, hab, maximize): población de 0 a 19 años.
12. `tertiary_education_pct` (talent, %, maximize): porcentaje de población con estudios superiores.
13. `tourism_nights_year` (market, pernoctaciones, maximize): volumen anual de pernoctaciones turísticas.

## 7.2 Mappings activos con Locatan
En `config/mappings/locatan.yaml` se encuentran validados los esquemas de extracción para 4 indicadores geoespaciales sobre el catálogo público de Locatan:
- `flat_land_share_pct` $\leftarrow$ modelo de pendientes de terreno.
- `flood_exposure_pct` $\leftarrow$ capas de riesgo y zonas inundables.
- `airport_distance_km` $\leftarrow$ cálculo de proximidad a infraestructuras aeroportuarias.
- `substation_distance_km` $\leftarrow$ cálculo de proximidad a subestaciones eléctricas.

## 7.3 Indicadores de sostenibilidad y energéticos en roadmap (P1/P2)
Para profundizar en la política de renovables, se incorporarán en las siguientes fases:
- `solar_pv_potential_kwh_kwp`: potencial de radiación y generación fotovoltaica anual.
- `wind_power_density_wm2`: densidad de potencia eólica a altura de buje.
- `renewable_suitable_land_pct`: suelo no protegido apto para implantación de energías renovables.
- `grid_hosting_capacity_mw`: capacidad de evacuación y vertido en subestación (requiere fuentes REE / e-distribución).
- `water_stress_index`: índice de estrés hídrico de la cuenca hidrográfica.

---

# 8. INTEGRACIÓN DE PROVEEDORES Y GESTIÓN DE SNAPSHOTS

## 8.1 Locatan API y gobernanza de costes
- **Seguridad:** la clave `LOCATAN_API_KEY` se lee exclusivamente desde el `.env` raíz en procesos CLI de backend y scripts ETL. Nunca se expone al navegador ni a la API de análisis.
- **Presupuesto protegido:** el valor predeterminado de presupuesto de pago es 0 céntimos. El piloto opera únicamente sobre llamadas gratuitas documentadas (`catalog/fields`, `coverage/country`, `meta/fields`).
- **Resiliencia:** el cliente HTTP implementa límites estrictos de concurrencia, retroceso exponencial en reintentos y opción de ejecución `--dry-run`.

## 8.2 Principio de desacoplamiento por Snapshots (Offline Scoring)
- Durante la ejecución interactiva de un análisis, **el motor nunca realiza llamadas HTTP a proveedores externos**.
- Toda la evaluación se realiza sobre un artefacto inmutable y validado: un **Snapshot Parquet** (`data/snapshots/`).
- La plataforma opera en dos modos claramente diferenciados mediante configuración (`DATA_MODE`):
  1. `DATA_MODE=fixture`: utiliza el fixture validado de 19 regiones NUTS 2 de España con datos sintéticos auditados, permitiendo pruebas y demostraciones locales reproducibles sin coste.
  2. `DATA_MODE=real`: requiere un snapshot publicado que cumpla los criterios de calidad, vigencia temporal, cobertura mínima y derechos de persistencia de las observaciones.

---

# 9. GEOGRAFÍA Y CARTOGRAFÍA

- **Nivel geográfico:** NUTS 2 (Unión Europea, 244 regiones NUTS 2024 preparadas en local a partir de fuentes GISCO; 19 regiones para España en fixture).
- **Proyección y coordenadas:** GeoJSON en WGS84 (EPSG:4326).
- **Cartografía oficial y licencias:** se utiliza la cartografía estadística GISCO de Eurostat bajo condiciones de uso institucional no comercial y con atribución visible en los metadatos de la API (`GET /api/v1/regions`).
- **Profundización futura (P2):** agregaciones hacia NUTS 3, municipios y análisis a nivel de parcela mediante cuadrículas territoriales.

---

# 10. EXPERIENCIA DE USUARIO Y FRONTEND

La interfaz está construida en **Next.js (App Router), TypeScript estricto y Tailwind CSS**, y consta de los siguientes componentes acoplados armónicamente:

1. **Configurador (`components/configurator.tsx`):**
   - Selección de sector e instalación (perfil).
   - Selección de territorio (con indicador dinámico de regiones elegibles y cobertura media devuelta por `/api/v1/coverage`).
   - Sección de **Requisitos obligatorios** para ajustar umbrales mínimos/máximos (`pass`/`fail`).
   - Sliders de **Pesos de criterios** para adaptar las prioridades operativas de la empresa.
2. **Mapa interactivo (`components/region-map.tsx`):**
   - Renderizado vectorial de alto rendimiento con **MapLibre GL JS**.
   - Coloreado coroplético por banda de idoneidad (`scoreBand`: excelente, favorable, moderado, limitado, insuficiente).
   - Simbología clara para distinguir regiones excluidas por restricciones ambientales o con cobertura insuficiente.
3. **Panel de Ranking (`components/result-panels.tsx`):**
   - Visualización ordenada de regiones según el algoritmo conservador.
   - Puntuación, intervalo de incertidumbre, porcentaje de cobertura y etiqueta de compatibilidad (`compatible`, `provisional`, `incompatible`).
4. **Detalle Regional (`RegionPanel` en `components/result-panels.tsx`):**
   - Desglose pormenorizado de utilidades y puntos de contribución de cada métrica con gráfico de barras (Recharts).
   - Trazabilidad total de cada indicador: valor observado, unidad, fuente, año de referencia, licencia y advertencias de proxy.
   - Explicaciones deterministas generadas en lenguaje claro (`explanations` y `warnings`).
5. **Comparador multirregión (`Comparator` en `components/result-panels.tsx`):**
   - Permite comparar lado a lado hasta 3 regiones seleccionadas simultáneamente, confrontando indicadores, coberturas y puntuaciones.

---

# 11. INTELIGENCIA ARTIFICIAL Y EXPLICABILIDAD

- **Determinismo como base innegociable:** las decisiones de idoneidad, los rangos de incertidumbre y los descartes ambientales se calculan de manera 100% matemática y reproducible en el backend mediante `explain_region` (`backend/app/explanation/deterministic.py`).
- **Rol de la IA:** la inteligencia artificial complementa, asiste y redacta explicaciones ejecutivas, pero **nunca sustituye el cálculo de scoring ni inventa datos faltantes**.
- **Límites éticos y técnicos:** la IA tiene prohibido omitir alertas ambientales, convertir estimaciones regionales en garantías de viabilidad de parcelas o calificar como apta una ubicación que incumpla un requisito ambiental.

---

# 12. ARQUITECTURA TÉCNICA DEL REPOSITORIO

El proyecto sigue una estructura limpia, modular y orientada al dominio en `LocatanEPS/`:

```text
LocatanEPS/
├── .env.example                          # Plantilla de variables de entorno (LOCATAN_API_KEY, DATA_MODE)
├── compose.yaml                          # Definición de servicios contenerizados
├── Makefile                              # Automatización de tareas (bootstrap, dev, test, lint, contracts)
├── README.md                             # Documentación de arranque y operativa
├── IMPLEMENTATION_STATUS.md              # Registro vivo de entregas, pendientes y decisiones
├── roadmap.md                            # Hoja de ruta y arquitectura general
├── config/
│   ├── metrics.yaml                      # Catálogo y registro central de indicadores y límites
│   ├── mappings/
│   │   └── locatan.yaml                  # Mapeo de campos del catálogo de Locatan
│   └── profiles/                         # Perfiles declarativos YAML
│       ├── data_center.yaml              # Centro de datos
│       ├── factory.yaml                  # Fábrica generalista
│       └── theme_park.yaml               # Parque de atracciones
├── contracts/
│   ├── interface-v1.md                   # Contrato de la API REST v1
│   ├── openapi.json                      # Especificación OpenAPI exportada
│   ├── observation.schema.json           # Esquema JSON de observaciones
│   ├── snapshot.schema.json              # Esquema JSON de manifiestos Parquet
│   └── fixtures/                         # Fixtures de petición, respuesta y regiones
├── backend/
│   ├── pyproject.toml                    # Configuración de dependencias (FastAPI, NumPy, Pandas, PyArrow)
│   ├── app/
│   │   ├── main.py                       # Factoría de la aplicación FastAPI y middleware CORS
│   │   ├── api/                          # Rutas HTTP (/api/v1) y gestión de errores
│   │   ├── application/                  # Casos de uso: análisis, territorios, escenarios y contratos
│   │   ├── domain/                       # Modelos Pydantic, perfiles y motor de scoring (MCDA)
│   │   ├── ports/                        # Interfaces y contratos de persistencia
│   │   ├── infrastructure/               # Repositorios en memoria y adaptadores de snapshots Parquet
│   │   ├── geo/                          # Utilidades cartográficas y soporte NUTS
│   │   ├── providers/                    # Adaptadores de clientes externos (Locatan)
│   │   ├── etl/                          # Recolección, agregación y empaquetado de snapshots
│   │   └── explanation/                  # Generación de explicaciones deterministas
│   └── tests/                            # Suite de 53 pruebas automáticas con Pytest
├── frontend/
│   ├── package.json                      # Next.js 15, React, Tailwind, MapLibre, Recharts
│   ├── app/                              # Rutas de Next.js App Router y layout
│   ├── components/                       # Dashboard, Configurator, RegionMap, ResultPanels
│   ├── lib/                              # Cliente API TypeScript y utilidades de cálculo
│   ├── types/                            # Tipos generados sincronizados con OpenAPI
│   └── tests/                            # Pruebas unitarias (Vitest) y end-to-end (Playwright)
└── scripts/
    ├── data.py                           # CLI de recolección y QA de datos
    ├── dev.py                            # Orquestación de entorno de desarrollo local
    └── export_contracts.py               # Sincronización automática de OpenAPI y tipos TS
```

---

# 13. ESPECIFICACIÓN DE LA API REST (V1)

Todos los endpoints se exponen bajo el prefijo `/api/v1` con respuestas de error estandarizadas `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`:

- `GET /api/v1/health` $\rightarrow$ estado del servicio, `snapshot_id` activo y `data_mode` (`fixture` | `real`).
- `GET /api/v1/profiles` $\rightarrow$ listado de perfiles empresariales enriquecidos con etiquetas y metadatos de criterios.
- `GET /api/v1/profiles/{id}` $\rightarrow$ detalle del perfil especificado.
- `GET /api/v1/territories` $\rightarrow$ catálogo de territorios disponibles (e.g. `ES`, `EU27`) con estado de habilitación.
- `GET /api/v1/regions?country=ES&level=2` $\rightarrow$ GeoJSON FeatureCollection con geometrías y propiedades de las regiones.
- `GET /api/v1/coverage?profile_id={id}&country=ES` $\rightarrow$ evaluación de cobertura espacial previa al análisis (`eligible_regions`, `mean_coverage`, `warnings`).
- `GET /api/v1/snapshots/current` $\rightarrow$ metadatos del snapshot en uso (fecha, versión de métricas, proveedores).
- `POST /api/v1/analyses` $\rightarrow$ ejecución del análisis determinista para una configuración de perfil, pesos, restricciones y territorio. Devuelve `Analysis` con el ranking y puntuaciones.
- `GET /api/v1/analyses/{id}` $\rightarrow$ consulta de un análisis previamente ejecutado en la sesión.
- `GET /api/v1/analyses/{id}/regions/{region_id}` $\rightarrow$ consulta de `RegionDetail` con el desglose completo de métricas observadas, utilidades, restricciones evaluadas, advertencias y explicaciones textuales.

*Nota de diseño:* La comparación de regiones se realiza en el frontend recuperando los detalles (`RegionDetail`) de las regiones marcadas para comparar; no requiere endpoints de estado adicionales en backend. El endpoint de interpretación IA (`POST /api/v1/requirements/parse`) se añade en la Fase P1.

---

# 14. FASES Y ALCANCE DE DESARROLLO

## Fase P0 — Base MVP (Entregada y Verificada)
- Implementación completa del flujo vertical: frontend, API REST v1, scoring determinista y cartografía.
- 3 perfiles funcionales: Centro de datos, Fábrica generalista, Parque de atracciones.
- 13 métricas registradas en catálogo y 4 con mapeo a Locatan.
- Modo fixture con 19 regiones NUTS 2 españolas y geometría GISCO NUTS 2024 preparada.
- Cobertura mínima del 80%, tratamiento de datos ausentes e intervalos $[score_{\min}, score_{\max}]$.
- Ranking conservador por grupos de restricción (`compatible`, `unverified`, `incompatible`).
- 53 tests Pytest, pruebas Vitest y Playwright E2E superadas.

## Fase P1 — Sostenibilidad Avanzada y Asistente IA
- **Política transversal de sostenibilidad:** formalización de reglas obligatorias de exclusión ecológica y de riesgos naturales en todos los perfiles.
- **Espacios para energías renovables:** incorporación de métricas de potencial solar/eólico y compatibilidad de suelo para renovables.
- **Asistente de requisitos en lenguaje natural:** endpoint `/api/v1/requirements/parse` para traducir descripciones libres a perfiles estructurados.
- **Ejecución autenticada con Locatan:** validación de clave real de equipo, verificación de licencias y publicación del primer snapshot real con datos de España.

## Fase P2 — Análisis Territorial Fino y Local
- Descenso a escala NUTS 3 y análisis municipal.
- Cálculo de distancias en red y tiempos de desplazamiento por carretera (isócronas).
- Análisis específico de superficies continuas y disponibilidad de parcelas.
- Comprobación de capacidad de subestación con fuentes de operadores de red.

## Fase P3 — Especialización Industrial y Multi-organización
- Ampliación de perfiles (Centros logísticos, Plantas de baterías, Complejos turísticos).
- Persistencia de escenarios multiusuario (PostgreSQL / PostGIS).
- Exportación de informes ejecutivos en PDF/GeoJSON.

---

# 15. CRITERIOS DE ACEPTACIÓN Y CONTROL DE CALIDAD

La plataforma SiteOptima se considera conforme cuando satisface los siguientes criterios:

1. **Flujo completo funcional:** el usuario puede seleccionar un perfil empresarial, ajustar territorio, modificar pesos y requisitos obligatorios, ejecutar el análisis y recibir el mapa coroplético y el ranking en menos de 1 segundo de latencia.
2. **Exclusión ambiental garantizada:** ninguna región con un requisito en estado `fail` puede figurar como recomendación apta ni encabezar el ranking; queda relegada a la categoría `incompatible`.
3. **Manejo veraz de la incertidumbre:** los datos faltantes nunca se asumen como cero; las regiones con cobertura ponderada inferior al 80% quedan explícitamente marcadas como no evaluables (`insufficient_data`).
4. **Trazabilidad y reproducibilidad:** toda puntuación devuelta por el sistema es explicable mediante sus indicadores unitarios, utilidades ponderadas, fuentes originales, fechas de captura y advertencias metodológicas.
5. **Independencia en tiempo de análisis:** el motor de scoring evalúa sobre snapshots locales validados, garantizando funcionamiento sin caídas ante incidencias de red o saturación de APIs externas.
6. **Integridad de pruebas:** los cambios en el modelo de perfiles o scoring deben mantener en verde la suite completa de pruebas unitarias, de integración y end-to-end (`make test` y `make test-e2e`).

---

# 16. DIRECTRICES DE IMPLEMENTACIÓN PARA LA IA DE DESARROLLO

Cuando trabajes sobre este repositorio:

1. **Inspecciona y respeta el código existente:** no reescribas módulos funcionales sin necesidad. El repositorio cuenta con una arquitectura limpia basada en DDD y puertos/adaptadores.
2. **Conserva las convenciones técnicas:** utiliza Python 3.12, tipado estricto con Pydantic v2, FastAPI, NumPy/Pandas/PyArrow, Next.js 15 con App Router y TypeScript estricto.
3. **Mantén los contratos sincronizados:** si modificas modelos de API o rutas, regenera los contratos y tipos TypeScript (`make contracts`).
4. **No inventes datos ni simules licencias:** si un indicador o fuente externa no está acreditada, indícalo expresamente como pendiente de validación o métrica de demostración.
5. **Valida cada cambio con pruebas:** ejecuta las pruebas automatizadas del proyecto antes de dar por finalizada cualquier modificación.

# Contrato de datos

## Geografía

El identificador territorial es el código oficial NUTS 2024 y el nivel de análisis es NUTS 2. Las uniones se hacen por código. El GeoJSON usa EPSG:4326 con longitud y latitud. Las áreas para muestreo se calculan en EPSG:6933. El catálogo GISCO y la geometría para muestreo se preparan localmente con `make geography ARGS=--accept-gisco-terms`. El mapa usa polígonos GISCO a escala 1:1 millón, simplificados con control de topología y área. La demo aislada incluye límites esquemáticos etiquetados. [NUTS 2024 de GISCO](https://gisco-services.ec.europa.eu/distribution/v2/nuts/nuts-2024-files.html)

## Observaciones

[Observation JSON Schema](../contracts/observation.schema.json) define el intercambio entre adquisición y snapshot. Una fila corresponde a `(region_id, metric_id)`. `value` contiene el valor en la unidad del registro y es nulo cuando el estado indica que la observación no está disponible. `spatial_coverage` es la fracción de superficie representada cuando aplica. `dataset_vintage` conserva el periodo de origen y `fetched_at` la fecha de adquisición. Cada fila identifica fuente, proveedor, licencia, método y marcas de calidad.

[Registro de indicadores](../config/metrics.yaml) define rangos, unidades, método de agregación, límites fijos de utilidad, vigencia y proxies (incluyendo indicadores regionales de agua, temperatura e insolación marcados como `fixture_only` mientras no cuenten con serie real validada). [Mapping de Locatan](../config/mappings/locatan.yaml) registra qué claves están identificadas y la evidencia disponible. La cercanía a una subestación es un proxy para el acceso regional a infraestructura eléctrica. Verificar potencia eléctrica (`grid_demand_capacity_mw`), superficie continua (`parcel_area_ha`) o caudal diario (`water_demand_m3_day`) requiere evidencia directa del emplazamiento (`scope: site`).

## Snapshot

El directorio `DATA_DIR/<snapshot_id>/` contiene `regions.parquet`, `observations.parquet`, `geometry.geojson`, `manifest.json`, `qa_report.json` y `coverage_report.json`. El manifiesto tiene un [esquema versionado](../contracts/snapshot.schema.json) y verifica la integridad de los archivos mediante SHA-256. El proceso construye una carpeta inmutable y publica `current.json` de forma atómica tras validar. Los snapshots sintéticos usan un puntero separado y la demo arranca directamente con el fixture del repositorio.

Para habilitar un perfil real en un territorio debe haber al menos una región con cobertura ponderada de 45 % según los pesos por defecto y una observación material de Locatan. Las demás regiones del territorio pueden aparecer con cobertura insuficiente. Durante cada análisis se fija el identificador del snapshot. La puntuación pública requiere cobertura suficiente para los pesos solicitados. Los criterios sin datos aportan cero puntos, por lo que la puntuación publicada es conservadora y baja cuando la cobertura es baja; el rango publicado representa el efecto posible de los criterios desconocidos.

## Adquisición

La carga autenticada de datos se realiza fuera del dashboard. `make discover` genera un inventario local bajo `data/raw/locatan-catalogue`. `make collect` valida el contrato de un piloto puntual y presenta metadatos. El piloto regional muestrea celdas recortadas al polígono y conserva las agregaciones permitidas. Ver los argumentos con `make collect ARGS=--help`. La incorporación de indicadores ajenos al piloto requiere validar la granularidad, el periodo y los derechos de reutilización antes de importar su JSON de observaciones.

La demo usa únicamente el proveedor `fixture` y la fuente `synthetic_fixture` para los indicadores. El modo real valida los artefactos y rechaza observaciones sintéticas.

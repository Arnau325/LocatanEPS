# Plug&Place API v1

Prefijo `/api/v1`. Errores con `{error:{code,message,request_id}}`.

- GET /health · {status,snapshot_id,data_mode}
- GET /profiles · Profile[], con criterios enriquecidos
- GET /profiles/{id} · Profile
- GET /territories?level=2&snapshot_id=… · TerritoryOption[] para nivel NUTS 2 o 3; en modo live ofrece la UE-27 y Noruega.
- GET /regions?country=ES&level=2&snapshot_id=… · GeoJSON FeatureCollection con properties {region_id,name,country_code,level} y los campos `attribution` y `geography_source`. `country` admite códigos separados por comas; `level` admite 2 o 3.
- GET /coverage?profile_id=data_center&country=ES&level=2&snapshot_id=… · Admite `subtype_id` y `sustainability_enabled` opcionales. Resumen, `snapshot_id` y regiones con cobertura y motivos por indicador.
- GET /snapshots/current · {snapshot_id,created_at,geography_version,metric_registry_version,data_mode,providers,region_count,live}

En modo en directo, `/snapshots/current` incluye `live: true` y su identificador fija la versión de la geografía. `POST /analyses` consulta Locatan con la unión de criterios con peso positivo y requisitos introducidos. La consulta obtiene datos en NUTS 3; si se solicita nivel 2, la puntuación de cada NUTS 2 es la media de sus NUTS 3 con puntuación válida. La respuesta incluye `live`, `fetched_at`, `level` y, al nivel 2, `subregion_results` para explorar en el mapa la resolución NUTS 3. Las regiones sin datos suficientes conservan su detalle y devuelven una puntuación nula.
- POST /analyses · admite `subtype_id`, `sustainability_enabled` y `answers` opcionales además de `weights` y `constraints`
- GET /analyses/{id} · Analysis
- GET /analyses/{id}/regions/{region_id} · RegionDetail
- POST /requirements/parse · interpreta descripción empresarial y devuelve {recommended_profile_id,recommended_subtype_id,suggested_sustainability_enabled,suggested_answers,suggested_weights,suggested_constraints,...}

Profile {id,sector,name,description,version,default_subtype_id,business_objective,operational_needs,essential_requirements,key_preferences,criteria,allowed_constraints,subtypes,questionnaire,unmeasurable_indicators,methodological_limitations,warnings}. Cada criterio expone {metric_id,label,description,category,unit,direction,valid_min,valid_max,utility_type,utility_min,utility_max,aggregation,availability,weight,tier,pillar,rationale,weight_justification,is_hypothesis,proxy}. Cada restricción permitida expone {metric_id,label,description,unit,operators,scope,valid_min,valid_max,rationale,recommended_threshold}.

Analysis {analysis_id,snapshot_id,profile_id,subtype_id,sustainability_enabled,profile_version,algorithm_version,data_mode,level,live,fetched_at,subregion_results,ranking_method,results}. Result {region_id,name,country_code,rank,score,operational_score,sustainability_score,sustainability_weight,score_min,score_max,data_coverage,constraint_status,status,missing_metrics,warnings}. Constraint status compatible | incompatible | unverified. Status complete | provisional | insufficient_data. `score` admite valores nulos. `rank` empieza en 1 y sigue el criterio conservador. En los perfiles piloto, `rank=0` identifica regiones sin puntuación que siguen disponibles para el mapa.

RegionDetail extiende Result con metrics, constraints y explanations (lista de textos). Metric {metric_id,label,pillar,raw_value,unit,utility,weight,contribution_points,status,provider,source,source_url,licence,dataset_vintage,fetched_at,spatial_coverage,quality_flags,proxy}. Constraint {metric_id,label,operator,value,unit,status,observed_value,explanation,evidence} con status pass | fail | unverified. Valores de mediciones desconocidos son nulos.

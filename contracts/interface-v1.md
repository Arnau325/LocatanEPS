# SiteOptima API v1

Prefijo `/api/v1`. Errores con `{error:{code,message,request_id}}`.

- GET /health · {status,snapshot_id,data_mode}
- GET /profiles · Profile[], con criterios enriquecidos
- GET /profiles/{id} · Profile
- GET /territories?level=2 · TerritoryOption[] con {id,name,countries,enabled,region_count} para nivel NUTS 2 o 3
- GET /regions?country=ES&level=2 · GeoJSON FeatureCollection con properties {region_id,name,country_code,level} y los campos `attribution` y `geography_source`. El parámetro `country` admite códigos separados por comas y `level` admite 2 o 3
- GET /coverage?profile_id=data_center&country=ES&level=2 · {profile_id,countries,level,region_count,eligible_regions,mean_coverage,min_data_coverage,enabled,data_mode,warnings}
- GET /snapshots/current · {snapshot_id,created_at,geography_version,metric_registry_version,data_mode,providers,region_count}
- POST /analyses · ver fixture de petición
- GET /analyses/{id} · Analysis
- GET /analyses/{id}/regions/{region_id} · RegionDetail

Profile {id,sector,name,description,version,criteria,allowed_constraints,warnings}. Cada criterio expone {metric_id,label,description,unit,direction,weight,proxy}. Cada restricción permitida expone {metric_id,label,description,unit,operators,scope,valid_min,valid_max}.

Analysis {analysis_id,snapshot_id,profile_id,profile_version,algorithm_version,data_mode,ranking_method,results}. Result {region_id,name,country_code,rank,score,score_min,score_max,data_coverage,constraint_status,status,missing_metrics,warnings}. Constraint status compatible | incompatible | unverified. Status complete | provisional | insufficient_data. `score` admite valores nulos. `rank` empieza en 1 y sigue el criterio conservador.

RegionDetail extiende Result con metrics, constraints y explanations (lista de textos). Metric {metric_id,label,raw_value,unit,utility,weight,contribution_points,status,provider,source,source_url,licence,dataset_vintage,fetched_at,spatial_coverage,quality_flags,proxy}. Constraint {metric_id,label,operator,value,unit,status,observed_value,explanation,evidence} con status pass | fail | unverified. Valores de mediciones desconocidos son nulos.

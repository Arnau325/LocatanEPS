'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import maplibregl, { type GeoJSONSource, type Map as LibreMap, type Marker } from 'maplibre-gl';
import type { FeatureCollection, Geometry } from 'geojson';
import { Layers, Leaf, LocateFixed, Map as MapIcon, X } from 'lucide-react';
import type { Geography, MapColorMode, NutsLevel, Region, RegionCoverage } from '../lib/api/client';
import { constraintLabels, format, mapColors, percent, scoreColor } from '../lib/results';

const sourceId = 'nuts';
const subSourceId = 'nuts-sub';
const empty: FeatureCollection = { type: 'FeatureCollection', features: [] };
const emptyProvinceFeatures: Geography['features'] = [];
const featureState = (name: string) => ['boolean', ['feature-state', name], false] as const;
const diagnosticLabels: Record<string, string> = {
  absent: 'la API no devolvió valor',
  out_of_coverage: 'sin cobertura en la API',
  failed: 'consulta fallida',
  stale: 'dato demasiado antiguo',
  insufficient_coverage: 'cobertura espacial por debajo del mínimo del indicador',
  unmapped: 'el catálogo verificado de Locatan no ofrece un dato regional equivalente',
  invalid: 'dato inválido',
  invalid_response: 'respuesta incompatible',
  invalid_value: 'valor incompleto o fuera de rango',
  invalid_vintage: 'fecha del dato incompatible',
  future_dated: 'fecha del dato posterior a hoy',
  missing_source: 'falta la fuente',
  missing_source_url: 'falta el enlace de la fuente',
  missing_fetched_at: 'falta la fecha de consulta',
  missing_vintage: 'falta la fecha del dato',
  fetch_error_network: 'error de red al consultar la API',
  fetch_error_timeout: 'tiempo de espera agotado',
  fetch_error_not_sent: 'el lote quedó en cola y no se envió',
  outside_sample_coverage: 'Locatan marcó todos los puntos muestreados fuera de cobertura',
  outside_provider_coverage: 'Región fuera de la cobertura publicada para este indicador',
  free_tier_unavailable: 'Indicador fuera de la capa gratuita de Locatan',
  cache_pending: 'dato pendiente de descarga en segundo plano',
  fetch_error_missing_result: 'la API omitió el resultado',
  fetch_error_point: 'falló la consulta del punto',
  fetch_error_invalid_response: 'respuesta de lote incompatible',
  fetch_error: 'falló la consulta a la API',
  no_samples: 'no hay puntos de muestreo',
  mixed_sources_or_periods: 'fuentes o periodos incompatibles',
};

function diagnosticText(item: string) {
  const [, , reason] = item.split(':');
  const http = reason?.match(/^fetch_error_http_(\d+)$/);
  return http ? `error HTTP ${http[1]} en la consulta` : diagnosticLabels[reason] ?? reason ?? item;
}

function diagnosticColor(diagnostics: string[]) {
  const reasons = diagnostics.map((item) => item.split(':').at(-1) ?? '');
  if (reasons.some((reason) => reason.startsWith('fetch_error') || reason === 'failed')) return mapColors.apiError;
  if (reasons.includes('cache_pending')) return mapColors.unknown;
  if (reasons.some((reason) => /^(stale|invalid|insufficient_coverage|missing_)/.test(reason))) return mapColors.qualityError;
  return reasons.length ? mapColors.noData : mapColors.unknown;
}

const inEuropeanFrame = (longitude: number, latitude: number) =>
  longitude >= -32 && longitude <= 36 && latitude >= 27 && latitude <= 71.6;

function fit(map: LibreMap, features: Geography['features'], padding = 42) {
  const allBounds = new maplibregl.LngLatBounds();
  const europeBounds = new maplibregl.LngLatBounds();
  for (const { geometry } of features) {
    const polygon = geometry as { type: 'Polygon' | 'MultiPolygon'; coordinates: number[][][] | number[][][][] };
    const points = (polygon.type === 'Polygon' ? polygon.coordinates.flat() : polygon.coordinates.flat(2)) as number[][];
    for (const [longitude, latitude] of points) {
      allBounds.extend([longitude, latitude]);
      if (features.length > 1 && inEuropeanFrame(longitude, latitude)) {
        europeBounds.extend([longitude, latitude]);
      }
    }
  }
  const bounds = !europeBounds.isEmpty() ? europeBounds : allBounds;
  const container = map.getContainer();
  const inset = Math.min(padding, Math.floor(Math.min(container.clientWidth, container.clientHeight) / 5));
  if (inset > 0 && !bounds.isEmpty()) map.fitBounds(bounds, { padding: inset, duration: 450, maxZoom: 8 });
}

function ringCenter(ring: number[][]): [number, number] {
  const vertices = ring.length > 1 ? ring.slice(0, -1) : ring;
  let lon = 0;
  let lat = 0;
  for (const [x, y] of vertices) {
    lon += x;
    lat += y;
  }
  return [lon / vertices.length, lat / vertices.length];
}

function ringSpan(ring: number[][]): number {
  let minX = Infinity;
  let maxX = -Infinity;
  let minY = Infinity;
  let maxY = -Infinity;
  for (const [x, y] of ring) {
    if (x < minX) minX = x;
    if (x > maxX) maxX = x;
    if (y < minY) minY = y;
    if (y > maxY) maxY = y;
  }
  return (maxX - minX) * (maxY - minY);
}

function labelCenter(geometry: Geography['features'][number]['geometry']): [number, number] {
  const polygon = geometry as { type: 'Polygon' | 'MultiPolygon'; coordinates: number[][][] | number[][][][] };
  if (polygon.type === 'Polygon') {
    return ringCenter((polygon.coordinates as number[][][])[0]);
  }
  const rings = (polygon.coordinates as number[][][][]).map((part) => part[0]);
  const largest = rings.reduce((best, current) => ringSpan(current) > ringSpan(best) ? current : best, rings[0]);
  return ringCenter(largest);
}

function tooltip(
  name: string,
  regionId: string,
  region?: Region,
  parentName?: string,
  coverage?: RegionCoverage,
  provinceSummary?: { mean: number; scored: number; total: number },
) {
  const content = document.createElement('div');
  const title = document.createElement('strong');
  title.textContent = `${name} (${regionId})`;
  content.append(title);
  if (parentName) {
    const sub = document.createElement('div');
    sub.textContent = `Subregión NUTS 3 · ${parentName}`;
    content.append(sub);
  }
  if (region) {
    const line = document.createElement('div');
    line.textContent = `${format(region.score)} / 100 · ${percent(region.data_coverage)} · ${constraintLabels[region.constraint_status]}`;
    content.append(line);
    if ((region.sustainability_weight ?? 0) > 0 && region.sustainability_score != null) {
      const sustLine = document.createElement('div');
      sustLine.textContent = `🌱 Sostenibilidad: ${format(region.sustainability_score)} / 100 (${format((region.sustainability_weight ?? 0) * 100, 1)} % peso)`;
      content.append(sustLine);
    }
    for (const diagnostic of region.coverage_diagnostics ?? []) {
      const detail = document.createElement('div');
      detail.textContent = `${diagnostic.split(':')[0]}: ${diagnosticText(diagnostic)}`;
      content.append(detail);
    }
  } else if (coverage) {
    const line = document.createElement('div');
    line.textContent = `${coverage.eligible ? 'Evaluable' : 'Datos insuficientes'} · ${percent(coverage.data_coverage)}`;
    content.append(line);
  }
  if (provinceSummary) {
    const average = document.createElement('div');
    average.textContent = `Media de provincias NUTS 3: ${format(provinceSummary.mean)} / 100 (${provinceSummary.scored} de ${provinceSummary.total} con puntuación)`;
    content.append(average);
  }
  return content;
}

type Props = {
  geography?: Geography;
  subregionsGeography?: Geography;
  level: NutsLevel;
  colorMode?: MapColorMode;
  hasSustainabilityLayer?: boolean;
  results: Region[];
  subregionResults?: Region[];
  coverage?: RegionCoverage[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  onLevelChange: (level: NutsLevel) => void;
  onColorModeChange?: (mode: MapColorMode) => void;
};

function regionDisplayValue(region: Region | undefined, mode: MapColorMode): number | null | undefined {
  if (!region) return undefined;
  return mode === 'sustainability' ? region.sustainability_score : region.score;
}

export function RegionMap({
  geography,
  subregionsGeography,
  level,
  colorMode = 'global',
  hasSustainabilityLayer = false,
  results,
  subregionResults = [],
  coverage,
  selected,
  onSelect,
  onLevelChange,
  onColorModeChange,
}: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<LibreMap | null>(null);
  const markers = useRef<Marker[]>([]);
  const hoveredSub = useRef<string | null>(null);
  const activeParent = useMemo(
    () => level === 2 && selected
      ? geography?.features.find((feature) => feature.properties.region_id === selected.slice(0, 4))
      : undefined,
    [geography, level, selected],
  );
  const childSubregions = useMemo(
    () => activeParent && subregionsGeography
      ? subregionsGeography.features.filter((feature) =>
        feature.properties.region_id.startsWith(activeParent.properties.region_id))
      : [],
    [activeParent, subregionsGeography],
  );
  const provinceFeatures = subregionsGeography?.features ?? emptyProvinceFeatures;
  const latest = useRef({
    onSelect, results, provinceResults: subregionResults, coverage, level,
    parentName: activeParent?.properties.name, provinceFeatures,
  });
  const [ready, setReady] = useState(false);
  const [mapError, setMapError] = useState(false);

  useEffect(() => {
    latest.current = {
      onSelect, results, provinceResults: subregionResults, coverage, level,
      parentName: activeParent?.properties.name, provinceFeatures,
    };
  }, [onSelect, results, subregionResults, coverage, level, activeParent, provinceFeatures]);

  useEffect(() => {
    if (!container.current) return;
    let instance: LibreMap;
    try {
      instance = new maplibregl.Map({
        container: container.current,
        style: { version: 8, sources: {}, layers: [{ id: 'sea', type: 'background', paint: { 'background-color': '#e2edf1' } }] },
        center: [10, 53],
        zoom: 3.4,
        renderWorldCopies: false,
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
      });
    } catch {
      const update = window.requestAnimationFrame(() => setMapError(true));
      return () => window.cancelAnimationFrame(update);
    }
    map.current = instance;
    instance.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12 });

    const clearSubHover = () => {
      if (hoveredSub.current) {
        instance.setFeatureState({ source: subSourceId, id: hoveredSub.current }, { hover: false });
        hoveredSub.current = null;
      }
    };

    instance.once('load', () => {
      instance.addSource(sourceId, { type: 'geojson', promoteId: 'region_id', data: empty });
      instance.addSource(subSourceId, { type: 'geojson', promoteId: 'region_id', data: empty });
      instance.addLayer({
        id: 'regions', type: 'fill', source: sourceId,
        paint: {
          'fill-color': ['coalesce', ['feature-state', 'color'], mapColors.idle],
          'fill-opacity': ['case', [...featureState('selected')], 0.94, 0.84],
        },
      });
      instance.addLayer({
        id: 'boundaries', type: 'line', source: sourceId,
        paint: {
          'line-color': '#ffffff',
          'line-width': ['interpolate', ['linear'], ['zoom'], 3, 0.45, 5, 0.85, 7, 1.3],
          'line-opacity': 0.92,
        },
      });
      instance.addLayer({
        id: 'requirements', type: 'line', source: sourceId,
        paint: {
          'line-color': ['case', [...featureState('excluded')], '#4b4e5b', '#624591'],
          'line-opacity': ['case', [...featureState('flagged')], 1, 0],
          'line-width': 2,
          'line-dasharray': [2, 2],
        },
      });
      instance.addLayer({
        id: 'subregions-fill', type: 'fill', source: subSourceId,
        paint: {
          'fill-color': ['coalesce', ['feature-state', 'color'], mapColors.idle],
          'fill-opacity': ['case', [...featureState('selected')], 0.94, [...featureState('hover')], 0.9, 0.84],
        },
      });
      instance.addLayer({
        id: 'subregions-casing', type: 'line', source: subSourceId,
        paint: { 'line-color': '#ffffff', 'line-width': 1.15, 'line-opacity': 0.92 },
      });
      instance.addLayer({
        id: 'subregions-selected', type: 'line', source: subSourceId,
        paint: {
          'line-color': '#143b53',
          'line-opacity': ['case', [...featureState('selected')], 1, 0],
          'line-width': 2.5,
        },
      });
      instance.addLayer({
        id: 'selected', type: 'line', source: sourceId,
        paint: {
          'line-color': '#143b53',
          'line-opacity': ['case', [...featureState('selected')], 1, 0],
          'line-width': 3,
        },
      });
      instance.on('mousemove', (event) => {
        const hits = instance.queryRenderedFeatures(event.point, { layers: ['subregions-fill', 'regions'] });
        const hit = hits[0];
        if (!hit) {
          clearSubHover();
          instance.getCanvas().style.cursor = '';
          popup.remove();
          return;
        }
        const { region_id, name } = hit.properties ?? {};
        if (typeof region_id !== 'string') return;
        instance.getCanvas().style.cursor = 'pointer';
        if (hit.layer.id === 'subregions-fill') {
          if (hoveredSub.current !== region_id) {
            clearSubHover();
            hoveredSub.current = region_id;
            instance.setFeatureState({ source: subSourceId, id: region_id }, { hover: true });
          }
          popup.setLngLat(event.lngLat)
            .setDOMContent(tooltip(
              name,
              region_id,
              latest.current.provinceResults.find((result) => result.region_id === region_id),
              latest.current.parentName,
            ))
            .addTo(instance);
          return;
        }
        clearSubHover();
        popup.setLngLat(event.lngLat)
          .setDOMContent(tooltip(
            name,
            region_id,
            latest.current.results.find((result) => result.region_id === region_id),
            undefined,
            latest.current.coverage?.find((item) => item.region_id === region_id),
            (() => {
              if (latest.current.level !== 2) return undefined;
              const children = latest.current.provinceResults.filter((item) => item.region_id.startsWith(region_id));
              const scored = children.flatMap((item) => item.score === null ? [] : [item.score]);
              return scored.length
                ? {
                  mean: scored.reduce((sum, score) => sum + score, 0) / scored.length,
                  scored: scored.length,
                  total: latest.current.provinceFeatures.filter((feature) =>
                    feature.properties.region_id.startsWith(region_id)).length,
                }
                : undefined;
            })(),
          ))
          .addTo(instance);
      });
      instance.on('click', (event) => {
        const id = instance.queryRenderedFeatures(event.point, { layers: ['subregions-fill', 'regions'] })[0]?.properties?.region_id;
        if (typeof id === 'string') latest.current.onSelect(id);
      });
      setReady(true);
    });
    return () => {
      for (const marker of markers.current) marker.remove();
      markers.current = [];
      popup.remove();
      instance.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    if (!ready || !map.current || !geography) return;
    const source = map.current.getSource<GeoJSONSource>(sourceId);
    source?.setData({
      type: 'FeatureCollection',
      features: geography.features.map((feature) => ({
        ...feature,
        type: 'Feature',
        geometry: feature.geometry as unknown as Geometry,
      })),
    });
    const instance = map.current;
    const element = instance.getContainer();
    if (element.clientWidth && element.clientHeight) {
      fit(instance, geography.features);
      return;
    }
    const resize = new ResizeObserver(() => {
      if (!element.clientWidth || !element.clientHeight) return;
      instance.resize();
      fit(instance, geography.features);
      resize.disconnect();
    });
    resize.observe(element);
    return () => resize.disconnect();
  }, [geography, ready]);

  useEffect(() => {
    const instance = map.current;
    if (!ready || !instance || !geography) return;
    const applyRegionState = () => {
      const byId = new Map(results.map((region) => [region.region_id, region]));
      const coverageById = new Map((coverage ?? []).map((item) => [item.region_id, item]));
      for (const { properties } of geography.features) {
        const region = byId.get(properties.region_id);
        const coverageRegion = coverageById.get(properties.region_id);
        const provinces = level === 2
          ? subregionResults.filter((item) => item.region_id.startsWith(properties.region_id))
          : [];
        const provinceScores = provinces.flatMap((item) => {
          const val = regionDisplayValue(item, colorMode);
          return val === null || val === undefined ? [] : [val];
        });
        const displayedScore = provinceScores.length
          ? provinceScores.reduce((sum, score) => sum + score, 0) / provinceScores.length
          : regionDisplayValue(region, colorMode);
        const diagnostics = [
          ...(region?.coverage_diagnostics ?? []),
          ...provinces.flatMap((item) => item.coverage_diagnostics ?? []),
        ];
        const reasonColor = diagnosticColor(diagnostics);
        instance.setFeatureState({ source: sourceId, id: properties.region_id }, {
          color: region?.constraint_status === 'incompatible' ? mapColors.excluded
            : displayedScore !== null && displayedScore !== undefined ? scoreColor(displayedScore)
              : diagnostics.length ? reasonColor
                : coverageRegion?.eligible ? mapColors.low
                  : region || coverageRegion || provinces.length ? mapColors.unknown : mapColors.idle,
          selected: properties.region_id === selected,
          flagged: region ? region.constraint_status !== 'compatible' : false,
          excluded: region?.constraint_status === 'incompatible',
        });
      }
    };
    // Reapply after GeoJSON setData has installed its promoted region IDs.
    instance.once('idle', applyRegionState);
    applyRegionState();
    return () => { instance.off('idle', applyRegionState); };
  }, [ready, results, subregionResults, level, colorMode, coverage, selected, geography]);

  useEffect(() => {
    const instance = map.current;
    if (!ready || !instance) return;
    hoveredSub.current = null;
    const subSource = instance.getSource<GeoJSONSource>(subSourceId);
    subSource?.setData({
      type: 'FeatureCollection',
      features: childSubregions.map((feature) => ({
        ...feature,
        type: 'Feature',
        geometry: feature.geometry as unknown as Geometry,
      })),
    });
    for (const marker of markers.current) marker.remove();
    markers.current = childSubregions.map((feature) => {
      const badge = document.createElement('span');
      badge.className = 'subregion-label';
      badge.textContent = feature.properties.name;
      return new maplibregl.Marker({ element: badge, anchor: 'center' })
        .setLngLat(labelCenter(feature.geometry))
        .addTo(instance);
    });
  }, [childSubregions, ready]);

  useEffect(() => {
    const instance = map.current;
    if (!ready || !instance) return;
    const applyChildState = () => {
      const childById = new Map(subregionResults.map((region) => [region.region_id, region]));
      const coverageById = new Map((coverage ?? []).map((item) => [item.region_id, item]));
      for (const feature of childSubregions) {
        const id = feature.properties.region_id;
        const child = childById.get(id);
        const coverageRegion = coverageById.get(id);
        const diagnostics = child?.coverage_diagnostics ?? [];
        const reasonColor = diagnosticColor(diagnostics);
        const childScore = regionDisplayValue(child, colorMode);
        instance.setFeatureState({ source: subSourceId, id }, {
          color: child ? (child.constraint_status === 'incompatible' ? mapColors.excluded
            : childScore !== null && childScore !== undefined ? scoreColor(childScore)
              : diagnostics.length ? reasonColor : mapColors.unknown)
            : coverageRegion?.eligible ? mapColors.low
              : coverageRegion ? mapColors.unknown : mapColors.idle,
          selected: id === selected,
          flagged: child ? child.constraint_status !== 'compatible' : false,
          excluded: child?.constraint_status === 'incompatible',
        });
      }
    };
    instance.once('idle', applyChildState);
    applyChildState();
    return () => { instance.off('idle', applyChildState); };
  }, [childSubregions, colorMode, coverage, subregionResults, ready, selected]);

  useEffect(() => {
    if (!selected || !map.current || !geography) return;
    const region = geography.features.find((feature) => feature.properties.region_id === selected)
      ?? provinceFeatures.find((feature) => feature.properties.region_id === selected);
    if (region) fit(map.current, [region], 64);
  }, [selected, geography, provinceFeatures]);

  const resetView = () => {
    onSelect(null);
    if (map.current && geography) fit(map.current, geography.features);
  };

  const legend = [
    ['noData', 'API sin datos'], ['apiError', 'Error de consulta'], ['qualityError', 'Dato antiguo/incompleto'],
    ['excluded', 'Incompatible'], ['unverified', 'Sin verificar'],
  ] as const;

  return (
    <div className="map-frame">
      <div ref={container} className="map-canvas" aria-label="Mapa interactivo de las regiones" data-testid="region-map" />
      {mapError && <div className="map-placeholder"><MapIcon size={30} /> Mapa no disponible. Selecciona una región en el ranking.</div>}
      {!mapError && (
        <div className="map-top-controls">
          <div className="map-level-switch" role="group" aria-label="Nivel NUTS en el mapa">
            <Layers size={14} aria-hidden="true" />
            <button type="button" aria-pressed={level === 2} onClick={() => onLevelChange(2)}>NUTS 2</button>
            <button type="button" aria-pressed={level === 3} onClick={() => onLevelChange(3)}>NUTS 3</button>
          </div>
          {hasSustainabilityLayer && onColorModeChange && (
            <div className="map-level-switch" role="group" aria-label="Capa del mapa">
              <Leaf size={13} aria-hidden="true" />
              <button type="button" aria-pressed={colorMode === 'global'} onClick={() => onColorModeChange('global')}>Idoneidad</button>
              <button type="button" aria-pressed={colorMode === 'sustainability'} onClick={() => onColorModeChange('sustainability')}>Sostenibilidad</button>
            </div>
          )}
          {activeParent && childSubregions.length > 0 && (
            <div className="map-drilldown-bar" data-testid="nuts3-drilldown">
              <span>Unidades NUTS 3 de <strong>{activeParent.properties.name}</strong> · {childSubregions.length}</span>
              <button type="button" className="drilldown-close" aria-label="Quitar selección" onClick={resetView}>
                <X size={14} />
              </button>
            </div>
          )}
        </div>
      )}
      {!mapError && geography && (
        <button className="map-reset icon-button" title="Ajustar al territorio" aria-label="Ajustar al territorio"
          onClick={resetView}><LocateFixed size={17} /></button>
      )}
      <div className="map-legend" aria-label="Leyenda del mapa">
        <strong>{colorMode === 'sustainability' ? '🌱 Sostenibilidad y renovables · puntuación' : 'Idoneidad territorial · puntuación'}</strong>
        <div className="map-score-scale" aria-label="Escala continua: 1, puntuación mínima; 100, puntuación máxima">
          <span>1</span><i /><span>100</span>
        </div>
        {legend.map(([band, label]) => (
          <span key={band}><i className={band === 'unverified' || band === 'excluded' ? 'dashed' : ''}
            style={{ '--swatch': mapColors[band] } as React.CSSProperties} />{label}</span>
        ))}
      </div>
      {geography?.attribution && <div className="map-attribution">{geography.attribution}</div>}
    </div>
  );
}

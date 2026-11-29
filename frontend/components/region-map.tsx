'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import maplibregl, { type GeoJSONSource, type Map as LibreMap, type Marker } from 'maplibre-gl';
import type { FeatureCollection, Geometry } from 'geojson';
import { Layers, Leaf, LocateFixed, Map as MapIcon, Maximize2, Minimize2, X } from 'lucide-react';
import type { Geography, MapColorMode, NutsLevel, Region, RegionCoverage } from '../lib/api/client';
import { formatMapTooltip, mapColors, scoreColor } from '../lib/results';

const sourceId = 'nuts';
const subSourceId = 'nuts-sub';
const empty: FeatureCollection = { type: 'FeatureCollection', features: [] };
const emptyProvinceFeatures: Geography['features'] = [];
const featureState = (name: string) => ['boolean', ['feature-state', name], false] as const;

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
  coverage?: RegionCoverage,
  colorMode: MapColorMode = 'global',
) {
  const data = formatMapTooltip(name, regionId, region, coverage, colorMode);
  const content = document.createElement('div');
  content.className = 'map-hover-card';
  const head = document.createElement('div');
  head.className = 'map-hover-head';
  const title = document.createElement('strong');
  title.textContent = data.title;
  head.append(title);
  content.append(head);
  if (data.meta) {
    const meta = document.createElement('div');
    meta.className = 'map-hover-meta';
    meta.textContent = data.meta;
    content.append(meta);
  }
  return content;
}

type Props = {
  geography?: Geography;
  subregionsGeography?: Geography;
  level: NutsLevel;
  colorMode?: MapColorMode;
  hasSustainabilityLayer?: boolean;
  mapOnly?: boolean;
  results: Region[];
  subregionResults?: Region[];
  coverage?: RegionCoverage[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  onLevelChange: (level: NutsLevel) => void;
  onColorModeChange?: (mode: MapColorMode) => void;
  onToggleMapOnly?: () => void;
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
  mapOnly = false,
  results,
  subregionResults = [],
  coverage,
  selected,
  onSelect,
  onLevelChange,
  onColorModeChange,
  onToggleMapOnly,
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
    onSelect, results, provinceResults: subregionResults, coverage, level, colorMode,
  });
  const [ready, setReady] = useState(false);
  const [mapError, setMapError] = useState(false);

  useEffect(() => {
    latest.current = {
      onSelect, results, provinceResults: subregionResults, coverage, level, colorMode,
    };
  }, [onSelect, results, subregionResults, coverage, level, colorMode]);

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
    const popup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 10 });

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
        id: 'perfect-score-outline', type: 'line', source: sourceId,
        paint: {
          'line-color': '#d6a83b',
          'line-width': ['interpolate', ['linear'], ['zoom'], 3, 0.7, 6, 1.15],
          'line-opacity': ['case', [...featureState('perfect')], 1, 0],
        },
      });
      instance.addLayer({
        id: 'requirements', type: 'line', source: sourceId,
        paint: {
          'line-color': ['case', [...featureState('excluded')], '#4b4e5b', '#624591'],
          'line-opacity': ['case', [...featureState('flagged')], 1, 0],
          'line-width': 1,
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
        id: 'subregions-perfect-outline', type: 'line', source: subSourceId,
        paint: {
          'line-color': '#d6a83b',
          'line-width': ['interpolate', ['linear'], ['zoom'], 3, 0.7, 6, 1.15],
          'line-opacity': ['case', [...featureState('perfect')], 1, 0],
        },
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
              undefined,
              latest.current.colorMode,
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
            latest.current.coverage?.find((item) => item.region_id === region_id),
            latest.current.colorMode,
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
    const instance = map.current;
    const element = container.current;
    if (!ready || !instance || !element) return;
    const observer = new ResizeObserver(() => {
      if (element.clientWidth && element.clientHeight) {
        instance.resize();
      }
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [ready]);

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
          pending: properties.level === 3 && diagnostics.some((item) => item.endsWith(':cache_pending')),
          perfect: displayedScore === 100,
          selected: properties.region_id === selected,
          flagged: region ? region.constraint_status !== 'compatible' : false,
          excluded: region?.constraint_status === 'incompatible',
        });
      }
    };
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
          pending: diagnostics.some((item) => item.endsWith(':cache_pending')),
          perfect: childScore === 100,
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

  const hasPending = [...results, ...subregionResults].some((region) =>
    region.coverage_diagnostics?.some((item) => item.endsWith(':cache_pending')));

  useEffect(() => {
    const instance = map.current;
    if (!ready || !instance || !hasPending) return;
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const paint = (highlight: boolean) => {
      for (const layer of ['regions', 'subregions-fill']) {
        const baseColor = ['coalesce', ['feature-state', 'color'], mapColors.idle];
        instance.setPaintProperty(layer, 'fill-color', highlight
          ? ['case', [...featureState('pending')], '#b6e4eb', baseColor]
          : baseColor);
      }
    };
    let highlight = true;
    paint(highlight);
    const timer = window.setInterval(() => {
      highlight = !highlight;
      paint(motion.matches || highlight);
    }, 850);
    return () => {
      window.clearInterval(timer);
      if (instance.getLayer('regions')) paint(false);
    };
  }, [ready, hasPending]);

  const resetView = () => {
    onSelect(null);
    if (map.current && geography) fit(map.current, geography.features);
  };

  const legend = [
    ['pending', 'Cargando datos'], ['noData', 'Sin datos'], ['apiError', 'Error al obtener datos'], ['qualityError', 'Datos insuficientes'],
    ['excluded', 'Incompatible'], ['unverified', 'Sin verificar'],
  ] as const;

  return (
    <div className="map-frame" data-map-only={mapOnly ? 'true' : 'false'}>
      <div ref={container} className="map-canvas" aria-label="Mapa interactivo de las regiones" data-testid="region-map" />
      {mapError && <div className="map-placeholder"><MapIcon size={30} /> Mapa no disponible. Selecciona una región en el ranking.</div>}
      {!mapError && (
        <div className="map-top-controls">
          {!mapOnly && (
            <>
              <div className="map-level-switch" role="group" aria-label="Nivel territorial del mapa">
                <Layers size={14} aria-hidden="true" />
                <button type="button" aria-pressed={level === 2} onClick={() => onLevelChange(2)}>Regiones</button>
                <button type="button" aria-pressed={level === 3} onClick={() => onLevelChange(3)}>Subregiones</button>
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
                  <span><strong>{activeParent.properties.name}</strong> · {childSubregions.length} {childSubregions.length === 1 ? 'subregión' : 'subregiones'}</span>
                  <button type="button" className="drilldown-close" aria-label="Quitar selección" onClick={resetView}>
                    <X size={14} />
                  </button>
                </div>
              )}
            </>
          )}
          {onToggleMapOnly && (
            <button
              type="button"
              className="map-only-button"
              aria-pressed={mapOnly}
              aria-keyshortcuts="M"
              aria-label={mapOnly ? 'Mostrar paneles' : 'Solo mapa'}
              title={mapOnly ? 'Mostrar paneles (M o Esc)' : 'Ocultar funcionalidades y ver solo el mapa (M)'}
              onClick={onToggleMapOnly}
            >
              {mapOnly ? <Minimize2 size={14} /> : <Maximize2 size={14} />}
              <span>{mapOnly ? 'Mostrar paneles' : 'Solo mapa'}</span>
              <kbd className="shortcut-kbd" aria-hidden="true">M</kbd>
            </button>
          )}
        </div>
      )}
      {!mapError && !mapOnly && geography && (
        <button className="map-reset icon-button" title="Ajustar al territorio" aria-label="Ajustar al territorio"
          onClick={resetView}><LocateFixed size={17} /></button>
      )}
      {!mapError && (
        <div className="map-legend" aria-label="Leyenda del mapa">
          <strong>{colorMode === 'sustainability' ? '🌱 Sostenibilidad · puntuación' : 'Idoneidad · puntuación'}</strong>
          <div className="map-score-scale" aria-label="Escala continua: 1, puntuación mínima; 100, puntuación máxima">
            <span>1</span><i /><span>100</span>
          </div>
          {legend.map(([band, label]) => (
            <span key={band}><i className={band === 'unverified' || band === 'excluded' ? 'dashed' : ''}
              style={{ '--swatch': band === 'pending' ? '#b6e4eb' : mapColors[band] } as React.CSSProperties} />{label}</span>
          ))}
        </div>
      )}
      {geography?.attribution && <div className="map-attribution">{geography.attribution}</div>}
    </div>
  );
}

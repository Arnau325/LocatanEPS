'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import maplibregl, { type GeoJSONSource, type Map as LibreMap, type Marker } from 'maplibre-gl';
import type { FeatureCollection, Geometry } from 'geojson';
import { Layers, LocateFixed, Map as MapIcon, X } from 'lucide-react';
import type { Geography, NutsLevel, Region, RegionCoverage } from '../lib/api/client';
import { constraintLabels, format, mapColors, percent, scoreBand } from '../lib/results';

const sourceId = 'nuts';
const subSourceId = 'nuts-sub';
const empty: FeatureCollection = { type: 'FeatureCollection', features: [] };
const featureState = (name: string) => ['boolean', ['feature-state', name], false] as const;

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

function tooltip(name: string, regionId: string, region?: Region, parentName?: string, coverage?: RegionCoverage) {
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
  } else if (coverage) {
    const line = document.createElement('div');
    line.textContent = `${coverage.eligible ? 'Evaluable' : 'Datos insuficientes'} · ${percent(coverage.data_coverage)}`;
    content.append(line);
  }
  return content;
}

type Props = {
  geography?: Geography;
  subregionsGeography?: Geography;
  level: NutsLevel;
  results: Region[];
  subregionResults?: Region[];
  coverage?: RegionCoverage[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  onLevelChange: (level: NutsLevel) => void;
};

export function RegionMap({
  geography, subregionsGeography, level, results, subregionResults = [], coverage, selected, onSelect, onLevelChange,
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

  const latest = useRef({ onSelect, results, subregionResults, coverage, parentName: activeParent?.properties.name });
  const [ready, setReady] = useState(false);
  const [mapError, setMapError] = useState(false);

  useEffect(() => {
    latest.current = { onSelect, results, subregionResults, coverage, parentName: activeParent?.properties.name };
  }, [onSelect, results, subregionResults, coverage, activeParent]);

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
          'fill-color': ['coalesce', ['feature-state', 'color'], '#0f4c5c'],
          'fill-opacity': ['case', [...featureState('selected')], 0.68, [...featureState('hover')], 0.6, 0.42],
        },
      });
      instance.addLayer({
        id: 'subregions-casing', type: 'line', source: subSourceId,
        paint: { 'line-color': '#ffffff', 'line-width': 2.5, 'line-opacity': 0.88 },
      });
      instance.addLayer({
        id: 'subregions-boundaries', type: 'line', source: subSourceId,
        paint: {
          'line-color': '#184e68',
          'line-width': 1.35,
          'line-dasharray': [2, 1.5],
          'line-opacity': 0.95,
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
              latest.current.subregionResults.find((result) => result.region_id === region_id),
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
          ))
          .addTo(instance);
      });
      instance.on('mouseleave', 'regions', () => {
        clearSubHover();
        instance.getCanvas().style.cursor = '';
        popup.remove();
      });
      instance.on('click', 'regions', (event) => {
        const id = event.features?.[0]?.properties.region_id;
        if (typeof id === 'string') latest.current.onSelect(id);
      });
      instance.on('click', 'subregions-fill', (event) => {
        const id = event.features?.[0]?.properties.region_id;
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
    const byId = new Map(results.map((region) => [region.region_id, region]));
    const coverageById = new Map((coverage ?? []).map((item) => [item.region_id, item]));
    for (const { properties } of geography.features) {
      const region = byId.get(properties.region_id);
      const coverageRegion = coverageById.get(properties.region_id);
      instance.setFeatureState({ source: sourceId, id: properties.region_id }, {
        color: region ? mapColors[scoreBand(region)]
          : coverageRegion?.eligible ? mapColors.low
            : coverageRegion ? mapColors.unknown : mapColors.idle,
        selected: properties.region_id === selected,
        flagged: region ? region.constraint_status !== 'compatible' : false,
        excluded: region?.constraint_status === 'incompatible',
      });
    }
  }, [ready, results, coverage, selected, geography]);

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
    const applyChildState = () => {
      const childById = new Map(subregionResults.map((region) => [region.region_id, region]));
      for (const feature of childSubregions) {
        const id = feature.properties.region_id;
        const child = childById.get(id);
        instance.setFeatureState({ source: subSourceId, id }, {
          color: child ? mapColors[scoreBand(child)] : mapColors.idle,
          selected: id === selected,
          flagged: child ? child.constraint_status !== 'compatible' : false,
          excluded: child?.constraint_status === 'incompatible',
        });
      }
    };
    instance.once('idle', applyChildState);
    for (const marker of markers.current) marker.remove();
    markers.current = childSubregions.map((feature) => {
      const badge = document.createElement('span');
      badge.className = 'subregion-label';
      badge.textContent = feature.properties.name;
      return new maplibregl.Marker({ element: badge, anchor: 'center' })
        .setLngLat(labelCenter(feature.geometry))
        .addTo(instance);
    });
    return () => { instance.off('idle', applyChildState); };
  }, [childSubregions, ready, subregionResults, selected]);

  useEffect(() => {
    if (!selected || !map.current || !geography) return;
    const region = geography.features.find((feature) => feature.properties.region_id === selected);
    if (region) fit(map.current, [region], 64);
  }, [selected, geography]);

  const resetView = () => {
    onSelect(null);
    if (map.current && geography) fit(map.current, geography.features);
  };

  const legend = [
    ['high', 'Alta · 75–100'], ['medium', 'Media · 50–<75'], ['low', 'Baja · <50'],
    ['unknown', 'Datos insuficientes'], ['excluded', 'Incompatible'], ['unverified', 'Sin verificar'],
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
          {activeParent && childSubregions.length > 0 && (
            <div className="map-drilldown-bar" data-testid="nuts3-drilldown">
              <span><strong>{activeParent.properties.name}</strong> · {childSubregions.length} {childSubregions.length === 1 ? 'unidad' : 'provincias'} NUTS 3</span>
              <button type="button" className="drilldown-close" aria-label="Cerrar desglose provincial" onClick={resetView}>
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
        <strong>Idoneidad territorial</strong>
        {legend.map(([band, label]) => (
          <span key={band}><i className={band === 'unverified' || band === 'excluded' ? 'dashed' : ''}
            style={{ '--swatch': mapColors[band] } as React.CSSProperties} />{label}</span>
        ))}
      </div>
      {geography?.attribution && <div className="map-attribution">{geography.attribution}</div>}
    </div>
  );
}

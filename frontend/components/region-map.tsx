'use client';

import { useEffect, useRef, useState } from 'react';
import maplibregl, { type GeoJSONSource, type Map as LibreMap } from 'maplibre-gl';
import type { FeatureCollection, Geometry } from 'geojson';
import { LocateFixed, Map as MapIcon } from 'lucide-react';
import type { Geography, Region, RegionCoverage } from '../lib/api/client';
import { constraintLabels, format, mapColors, percent, scoreBand } from '../lib/results';

const sourceId = 'nuts';
const empty: FeatureCollection = { type: 'FeatureCollection', features: [] };
const featureState = (name: string) => ['boolean', ['feature-state', name], false] as const;

function fit(map: LibreMap, features: Geography['features'], padding = 42) {
  const bounds = new maplibregl.LngLatBounds();
  for (const { geometry } of features) {
    const polygon = geometry as { type: 'Polygon' | 'MultiPolygon'; coordinates: number[][][] | number[][][][] };
    const points = (polygon.type === 'Polygon' ? polygon.coordinates.flat() : polygon.coordinates.flat(2)) as number[][];
    for (const [longitude, latitude] of points) bounds.extend([longitude, latitude]);
  }
  const container = map.getContainer();
  const inset = Math.min(padding, Math.floor(Math.min(container.clientWidth, container.clientHeight) / 5));
  if (inset > 0 && !bounds.isEmpty()) map.fitBounds(bounds, { padding: inset, duration: 450, maxZoom: 8 });
}

function tooltip(name: string, region?: Region, coverage?: RegionCoverage) {
  const content = document.createElement('div');
  const title = document.createElement('strong');
  title.textContent = name;
  content.append(title);
  if (region) {
    const line = document.createElement('div');
    line.textContent = region.score === null
      ? `Datos insuficientes · ${percent(region.data_coverage)}`
      : `${format(region.score)} / 100 · ${percent(region.data_coverage)} · ${constraintLabels[region.constraint_status]}`;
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
  results: Region[];
  coverage?: RegionCoverage[];
  selected: string | null;
  onSelect: (id: string) => void;
};

export function RegionMap({ geography, results, coverage, selected, onSelect }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<LibreMap | null>(null);
  const latest = useRef({ onSelect, results, coverage });
  const [ready, setReady] = useState(false);
  const [mapError, setMapError] = useState(false);

  useEffect(() => { latest.current = { onSelect, results, coverage }; }, [onSelect, results, coverage]);

  useEffect(() => {
    if (!container.current) return;
    let instance: LibreMap;
    try {
      instance = new maplibregl.Map({
        container: container.current,
        style: { version: 8, sources: {}, layers: [{ id: 'sea', type: 'background', paint: { 'background-color': '#e2edf1' } }] },
        center: [-4, 40],
        zoom: 4,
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
    instance.once('load', () => {
      instance.addSource(sourceId, { type: 'geojson', promoteId: 'region_id', data: empty });
      instance.addLayer({
        id: 'regions', type: 'fill', source: sourceId,
        paint: {
          'fill-color': ['coalesce', ['feature-state', 'color'], mapColors.idle],
          'fill-opacity': ['case', [...featureState('selected')], 1, 0.84],
        },
      });
      instance.addLayer({
        id: 'boundaries', type: 'line', source: sourceId,
        paint: { 'line-color': '#ffffff', 'line-width': 1.2, 'line-opacity': 0.95 },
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
        id: 'selected', type: 'line', source: sourceId,
        paint: {
          'line-color': '#143b53',
          'line-opacity': ['case', [...featureState('selected')], 1, 0],
          'line-width': 3,
        },
      });
      instance.on('mousemove', 'regions', (event) => {
        const { region_id, name } = event.features?.[0]?.properties ?? {};
        if (typeof region_id !== 'string') return;
        instance.getCanvas().style.cursor = 'pointer';
        popup.setLngLat(event.lngLat)
          .setDOMContent(tooltip(
            name, latest.current.results.find((result) => result.region_id === region_id),
            latest.current.coverage?.find((item) => item.region_id === region_id),
          ))
          .addTo(instance);
      });
      instance.on('mouseleave', 'regions', () => {
        instance.getCanvas().style.cursor = '';
        popup.remove();
      });
      instance.on('click', 'regions', (event) => {
        const id = event.features?.[0]?.properties.region_id;
        if (typeof id === 'string') latest.current.onSelect(id);
      });
      setReady(true);
    });
    return () => {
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
    const coverageById = new Map(coverage?.map((region) => [region.region_id, region]));
    for (const { properties } of geography.features) {
      const region = byId.get(properties.region_id);
      const availability = coverageById.get(properties.region_id);
      instance.setFeatureState({ source: sourceId, id: properties.region_id }, {
        color: region ? mapColors[scoreBand(region)]
          : availability ? mapColors[availability.eligible ? 'high' : 'unknown'] : mapColors.idle,
        selected: properties.region_id === selected,
        flagged: region ? region.constraint_status !== 'compatible' : false,
        excluded: region?.constraint_status === 'incompatible',
      });
    }
  }, [ready, results, selected, geography, coverage]);

  useEffect(() => {
    if (!selected || !map.current || !geography) return;
    const region = geography.features.find((feature) => feature.properties.region_id === selected);
    if (region) fit(map.current, [region], 64);
  }, [selected, geography]);

  const legend = coverage ? [['high', 'Evaluable'], ['unknown', 'Datos insuficientes']] as const : [
    ['high', 'Alta · 75–100'], ['medium', 'Media · 50–<75'], ['low', 'Baja · <50'],
    ['unknown', 'Datos insuficientes'], ['excluded', 'Incompatible'], ['unverified', 'Sin verificar'],
  ] as const;

  return (
    <div className="map-frame">
      <div ref={container} className="map-canvas" aria-label="Mapa interactivo de las regiones" data-testid="region-map" />
      {mapError && <div className="map-placeholder"><MapIcon size={30} /> Mapa no disponible. Consulta el listado de regiones.</div>}
      {!mapError && geography && (
        <button className="map-reset icon-button" title="Ajustar al territorio" aria-label="Ajustar al territorio"
          onClick={() => { if (map.current) fit(map.current, geography.features); }}><LocateFixed size={17} /></button>
      )}
      <div className="map-legend" aria-label="Leyenda del mapa">
        <strong>{coverage ? 'Cobertura del perfil' : 'Idoneidad territorial'}</strong>
        {legend.map(([band, label]) => (
          <span key={band}><i className={band === 'unverified' || band === 'excluded' ? 'dashed' : ''}
            style={{ '--swatch': mapColors[band] } as React.CSSProperties} />{label}</span>
        ))}
      </div>
      {geography?.attribution && <div className="map-attribution">{geography.attribution}</div>}
    </div>
  );
}

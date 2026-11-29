'use client';

import { BarChart3, ChevronRight, ClipboardCheck, Layers3, Leaf, MapPin, TriangleAlert, X } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import type { Detail, NutsLevel, Profile, Region, Subtype } from '../lib/api/client';
import { constraintLabels, coverageReason, format, percent, scoreBand } from '../lib/results';

export function Ranking({ results, selected, compared, onSelect, onCompare }: {
  results: Region[];
  selected: string | null;
  compared: string[];
  onSelect: (id: string) => void;
  onCompare: (id: string) => void;
}) {
  if (!results.length) return <div className="empty-state"><Layers3 size={24} /><p>El ranking aparecerá al ejecutar un análisis.</p></div>;
  const ordered = [...results].sort((a, b) =>
    (b.score ?? Number.NEGATIVE_INFINITY) - (a.score ?? Number.NEGATIVE_INFINITY)
      || b.score_min - a.score_min
      || a.name.localeCompare(b.name, 'es'),
  );
  return <ol className="ranking" aria-label="Ranking de regiones">
    {ordered.map((region, index) => <li key={region.region_id} className={selected === region.region_id ? 'active' : ''}>
      <button className="ranking-row" onClick={() => onSelect(region.region_id)} aria-pressed={selected === region.region_id}>
        <span className="rank-number">{String(index + 1).padStart(2, '0')}</span>
        <span className="rank-name"><strong>{region.name}</strong><small>{region.region_id} · {percent(region.data_coverage)}</small>
          <small className="rank-meta-line">
            <span className={region.constraint_status}>
              {constraintLabels[region.constraint_status]}{region.status === 'provisional' ? ' · Provisional' : ''}
            </span>
            {(region.sustainability_weight ?? 0) > 0 && region.sustainability_score != null && (
              <span
                className="sust-pill"
                title={`Sostenibilidad y renovables: ${format(region.sustainability_score)} / 100 (${format((region.sustainability_weight ?? 0) * 100, 1)} % del peso)`}
              >
                🌱 {format(region.sustainability_score, 0)}
              </span>
            )}
          </small>
        </span>
        <span className={`score-chip ${scoreBand(region)}`}>{format(region.score)}</span><ChevronRight size={14} />
      </button>
      <label className="compare-check"><input type="checkbox" checked={compared.includes(region.region_id)}
        disabled={compared.length === 3 && !compared.includes(region.region_id)} onChange={() => onCompare(region.region_id)}
        aria-label={`Comparar ${region.name}`} /> Comparar</label>
    </li>)}
  </ol>;
}

export function RegionPanel({ detail, error, busy, selected, level, subregions = [], activeProfile, activeSubtype, compared, close, compare }: {
  detail?: Detail;
  error?: string;
  busy: boolean;
  selected?: Region;
  level: NutsLevel;
  subregions?: { id: string; name: string }[];
  activeProfile?: Profile;
  activeSubtype?: Subtype | null;
  compared: string[];
  close: () => void;
  compare: (id: string) => void;
}) {
  if (!selected) return null;
  const activeCriteria = activeSubtype?.criteria ?? activeProfile?.criteria ?? [];
  const rationaleByMetric = Object.fromEntries(
    activeCriteria.map((criterion) => [criterion.metric_id, criterion.rationale ?? null]),
  );
  const unmeasurables = activeProfile?.unmeasurable_indicators ?? [];

  const chart = (detail?.metrics ?? []).filter((metric) => (metric.weight ?? 0) > 0 && metric.utility !== null && metric.utility !== undefined)
    .map((metric) => ({ name: metric.label, utility: Math.round((metric.utility ?? 0) * 100) }));

  const missingByMetric = new Map<string, { status: string; reasons: string[] }>();
  if (level === 3) {
    for (const diagnostic of detail?.coverage_diagnostics ?? selected.coverage_diagnostics ?? []) {
      const [metricId, status, reason] = diagnostic.split(':');
      if (!metricId || !status || !reason || reason === 'cache_pending') continue;
      const entry = missingByMetric.get(metricId) ?? { status, reasons: [] };
      entry.reasons.push(reason);
      missingByMetric.set(metricId, entry);
    }
  }
  const missingCount = missingByMetric.size;
  const labelsByMetric = new Map([
    ...activeCriteria.map((metric) => [metric.metric_id, metric.label] as const),
    ...(detail?.metrics ?? []).map((metric) => [metric.metric_id, metric.label] as const),
  ]);

  return <section className="detail-panel" aria-label="Detalle regional">
    <div className="panel-heading">
      <div className="panel-location"><MapPin size={16} /> {selected.region_id} · NUTS {level}</div>
      <button className="icon-button" aria-label="Cerrar detalle" onClick={close}><X size={18} /></button>
    </div>
    <h2>{selected.name}</h2>
    {activeProfile && (
      <div className="active-subtype-tag">
        {activeProfile.name}{activeSubtype ? ` · ${activeSubtype.name}` : ''}
      </div>
    )}
    <span className={`requirement-pill ${selected.constraint_status}`}>{constraintLabels[selected.constraint_status]}</span>
    <dl className="detail-numbers">
      <div><dt>Idoneidad</dt><dd>{format(selected.score)}<small> / 100</small></dd></div>
      <div><dt>Cobertura</dt><dd>{percent(selected.data_coverage)}</dd></div>
    </dl>
    <div className="pillar-breakdown" aria-label="Desglose operativa y sostenibilidad">
      <div className="pillar-row">
        <div className="pillar-row-head">
          <span>Base operativa <small>({format((1 - (selected.sustainability_weight ?? 0)) * 100, 1)} %)</small></span>
          <strong>{format(selected.operational_score)}<small> / 100</small></strong>
        </div>
        <div className="pillar-track" aria-hidden="true">
          <span className="pillar-fill operational" style={{ width: `${Math.max(0, Math.min(100, selected.operational_score ?? 0))}%` }} />
        </div>
      </div>
      <div className="pillar-row">
        <div className="pillar-row-head">
          <span className="pillar-sust-label">
            <Leaf size={12} /> Sostenibilidad y renovables <small>({format((selected.sustainability_weight ?? 0) * 100, 1)} %)</small>
          </span>
          <strong>
            {(selected.sustainability_weight ?? 0) > 0
              ? <>{format(selected.sustainability_score)}<small> / 100</small></>
              : <small>Desactivada</small>}
          </strong>
        </div>
        {(selected.sustainability_weight ?? 0) > 0 && (
          <div className="pillar-track" aria-hidden="true">
            <span className="pillar-fill sustainability" style={{ width: `${Math.max(0, Math.min(100, selected.sustainability_score ?? 0))}%` }} />
          </div>
        )}
      </div>
    </div>
    {selected.data_coverage < 0.7 && <p className="data-confidence-notice" role="note">
      {selected.data_coverage < 0.45
        ? 'Hay pocos datos para puntuar esta región con suficiente confianza; se muestra sin puntuación.'
        : 'Hay pocos datos disponibles. La puntuación se ha ajustado a la baja y puede cambiar cuando llegue más información.'}
    </p>}
    {missingCount > 0 && <details className="missing-data-notice">
      <summary
        aria-label={missingCount === 1 ? '1 indicador sin dato utilizable' : `${missingCount} indicadores sin dato utilizable`}
        title="Datos sin valor utilizable"
      >
        <TriangleAlert size={14} aria-hidden="true" />
      </summary>
      <ul>
        {[...missingByMetric].map(([metricId, { status, reasons }]) => <li key={metricId}>
          <strong>{labelsByMetric.get(metricId) ?? metricId}</strong> · {coverageReason(status, reasons)}
        </li>)}
      </ul>
    </details>}
    <p className="interval">Rango posible <strong>{format(selected.score_min)}–{format(selected.score_max)}</strong></p>
    <p className="muted">El rango recoge el efecto de los datos faltantes.</p>
    <button className="secondary-button" disabled={compared.length === 3 && !compared.includes(selected.region_id)}
      onClick={() => compare(selected.region_id)}><BarChart3 size={17} />
      {compared.includes(selected.region_id) ? 'Quitar del comparador' : 'Añadir al comparador'}
    </button>
    {subregions.length > 0 && <>
      <h3>Provincias / subregiones (NUTS 3)</h3>
      <div className="subregion-pills">
        {subregions.map((item) => <span key={item.id}>{item.name} <small>{item.id}</small></span>)}
      </div>
    </>}
    {busy && <p role="status" className="muted">Cargando indicadores…</p>}
    {error && <p role="alert" className="error-box">{error}</p>}
    {detail && <>
      <h3>Lectura del resultado</h3>
      {[...new Set([...detail.explanations, ...detail.warnings])].map((item) => <p className="detail-insight" key={item}>{item}</p>)}
      {detail.constraints.length > 0 && <><h3>Requisitos evaluados</h3><ul className="detail-list">
        {detail.constraints.map((item) => <li key={`${item.metric_id}-${item.operator}`}>
          <strong>
            {item.label}{' '}
            <small className={`constraint-tag ${item.status}`}>
              {item.status === 'pass' ? 'Cumple' : item.status === 'fail' ? 'Incumple' : 'Verificación local'}
            </small>
          </strong>
          <span>{item.explanation}</span>
        </li>)}
      </ul></>}
      <h3>Utilidad por criterio activo</h3>
      {chart.length ? <div className="detail-chart" aria-hidden="true">
        <ResponsiveContainer width="100%" height={Math.max(115, chart.length * 29 + 30)} minWidth={0}>
          <BarChart data={chart} layout="vertical" margin={{ left: 0, right: 8 }}>
            <CartesianGrid horizontal={false} stroke="#e5eaee" /><XAxis type="number" domain={[0, 100]} tick={{ fontSize: 10 }} />
            <YAxis type="category" dataKey="name" width={110} tickFormatter={(label: string) => label.length > 19 ? `${label.slice(0, 17)}…` : label} tick={{ fontSize: 10 }} />
            <Tooltip /><Bar dataKey="utility" name="Utilidad / 100" fill="#2a847b" radius={[0, 4, 4, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div> : <p className="muted">Sin métricas puntuables.</p>}
      <h3>Indicadores y fuentes</h3>
      <ul className="detail-list">
        {detail.metrics.filter((m) => m.weight > 0 || m.quality_flags.some((flag) => [
          'outside_provider_coverage', 'outside_sample_coverage', 'free_tier_unavailable', 'licence_restricted',
        ].includes(flag)) || detail.metrics.every((x) => x.weight === 0)).map((metric) => <li key={metric.metric_id}>
          <strong className="metric-item-title">
            {metric.label}
            {metric.pillar === 'sustainability' && <span className="pillar-badge sustainability"><Leaf size={10} /> Sostenible</span>}
          </strong>
          <span>{metric.raw_value == null
            ? `Sin dato utilizable · ${coverageReason(metric.status, metric.quality_flags)}`
            : `${format(metric.raw_value)} ${metric.unit}`}
            {metric.utility != null && ` · utilidad ${percent(metric.utility)} · ${format(metric.contribution_points)} pt`}</span>
          <span>Peso efectivo {percent(metric.weight)}{metric.spatial_coverage != null && ` · cobertura espacial ${percent(metric.spatial_coverage)}`}</span>
          {rationaleByMetric[metric.metric_id] && (
            <span className="metric-rationale">Influencia sectorial: {rationaleByMetric[metric.metric_id]}</span>
          )}
          {metric.quality_flags.includes('reduced_sampling') && <small>El tamaño del territorio reduce la resolución del muestreo.</small>}
          {metric.provider && <span>{metric.provider === 'fixture' ? 'Indicador simulado' : `Fuente: ${metric.source ?? metric.provider}`}
            {metric.dataset_vintage && ` · ${metric.dataset_vintage}`}</span>}
          {metric.source_url && /^https?:\/\//i.test(metric.source_url) && <a href={metric.source_url} target="_blank" rel="noreferrer">Consultar fuente</a>}
          {metric.quality_flags.includes('mixed_elevation_models') && (
            <small>Pendientes de modelos de elevación con distinta resolución. El indicador aporta menos puntos.</small>
          )}
          {metric.quality_flags.includes('undated_static_source') && (
            <small>Locatan no indica la fecha de origen. El indicador aporta menos puntos.</small>
          )}
          {metric.quality_flags.includes('partial_spatial_evidence') && (
            <small>Cobertura espacial parcial. El indicador aporta menos puntos.</small>
          )}
          {metric.proxy && <small>{metric.proxy}</small>}
        </li>)}
      </ul>
      {unmeasurables.length > 0 && (
        <div className="detail-unmeasurable">
          <h3><ClipboardCheck size={15} /> Verificaciones pendientes en parcela</h3>
          <p className="muted">Aspectos críticos para este perfil que no cubren las estadísticas regionales y deben comprobarse localmente:</p>
          <ul className="detail-list">
            {unmeasurables.map((item) => (
              <li key={item.name}>
                <strong>{item.name}</strong>
                <span>{item.recommended_verification}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </>}
  </section>;
}

export function Comparator({ details, busy, error, close }: { details: Detail[]; busy: boolean; error?: string; close: () => void }) {
  const metrics = (details[0]?.metrics ?? []).filter((m) => m.weight > 0);
  const totals = details.map((detail) => ({ name: detail.name, score: detail.score, minimum: detail.score_min }));

  return <section className="comparison-panel" aria-label="Comparador de regiones">
    <div className="section-head"><h2>Comparación regional</h2><button className="icon-button" aria-label="Cerrar comparador" onClick={close}><X size={18} /></button></div>
    {busy && <p role="status">Cargando datos comparables…</p>}
    {error && <p role="alert" className="error-box">{error}</p>}
    {!busy && !error && details.length < 2 && <p>Selecciona entre dos y tres regiones en el ranking.</p>}
    {!busy && !error && details.length >= 2 && <>
      <div className="comparison-chart" aria-hidden="true">
        <ResponsiveContainer width="100%" height={215} minWidth={0}>
          <BarChart data={totals}><CartesianGrid vertical={false} stroke="#e5eaee" /><XAxis dataKey="name" tick={{ fontSize: 12 }} />
            <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} /><Tooltip />
            <Bar dataKey="minimum" name="Puntuación mínima" fill="#8ab8bd" radius={[4, 4, 0, 0]} />
            <Bar dataKey="score" name="Puntuación pública" fill="#157866" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="comparison-table"><table>
        <thead><tr><th scope="col">Indicador</th>{details.map((detail) => <th scope="col" key={detail.region_id}>{detail.name}</th>)}</tr></thead>
        <tbody>
          <tr><th scope="row">Idoneidad / 100</th>{details.map((detail) => <td key={detail.region_id}>{format(detail.score)}</td>)}</tr>
          <tr><th scope="row">Base operativa / 100</th>{details.map((detail) => <td key={detail.region_id}>
            {format(detail.operational_score)}
            <small>Peso {format((1 - (detail.sustainability_weight ?? 0)) * 100, 1)} %</small>
          </td>)}</tr>
          <tr><th scope="row">🌱 Sostenibilidad y renovables / 100</th>{details.map((detail) => <td key={detail.region_id}>
            {(detail.sustainability_weight ?? 0) > 0 ? format(detail.sustainability_score) : 'Desactivada'}
            {(detail.sustainability_weight ?? 0) > 0 && <small>Peso {format((detail.sustainability_weight ?? 0) * 100, 1)} %</small>}
          </td>)}</tr>
          <tr><th scope="row">Diferencia frente a {details[0].name}</th>{details.map((detail) => <td key={detail.region_id}>
            {detail.score === null || details[0].score === null ? '—' : `${format(detail.score - details[0].score)} pt`}
          </td>)}</tr>
          <tr><th scope="row">Cobertura</th>{details.map((detail) => <td key={detail.region_id}>{percent(detail.data_coverage)}</td>)}</tr>
          <tr><th scope="row">Requisitos</th>{details.map((detail) => <td key={detail.region_id}>{constraintLabels[detail.constraint_status]}</td>)}</tr>
          {metrics.map((metric) => <tr key={metric.metric_id}><th scope="row">{metric.label}</th>
            {details.map((detail) => {
              const item = detail.metrics.find((candidate) => candidate.metric_id === metric.metric_id);
              return <td key={detail.region_id}>{item?.raw_value == null ? 'Sin dato' : `${format(item.raw_value)} ${item.unit}`}
                {item?.utility != null && <small>Utilidad {percent(item.utility)}</small>}</td>;
            })}
          </tr>)}
          <tr><th scope="row">Advertencias</th>{details.map((detail) => <td key={detail.region_id}>{detail.warnings.join(' ') || '—'}</td>)}</tr>
        </tbody>
      </table></div>
    </>}
  </section>;
}

import type { Detail, MapColorMode, Region, RegionCoverage } from './api/client';

export const format = (value: number | null | undefined, maximumFractionDigits = 1) =>
  value == null ? '—' : new Intl.NumberFormat('es-ES', { maximumFractionDigits }).format(value);

export const formatScore = (value: number | null | undefined) =>
  value == null ? '—' : new Intl.NumberFormat('es-ES', {
    minimumFractionDigits: 4,
    maximumFractionDigits: 4,
  }).format(value);

export const percent = (value: number) => `${format(value * 100, 0)} %`;

export const constraintLabels = {
  compatible: 'Compatible',
  incompatible: 'Incompatible',
  unverified: 'Sin verificar',
} satisfies Record<Region['constraint_status'], string>;

export const mapColors = {
  high: '#279579',
  medium: '#e2b75f',
  low: '#da8c79',
  unknown: '#a9b8c5',
  noData: '#8298a8',
  apiError: '#d0784d',
  qualityError: '#b56b83',
  excluded: '#a0a3b4',
  unverified: '#7964a1',
  idle: '#bacdd5',
};

const scoreStops = [
  { score: 1, color: [178, 24, 43] },
  { score: 25, color: [239, 138, 98] },
  { score: 50, color: [253, 220, 114] },
  { score: 75, color: [145, 207, 96] },
  { score: 100, color: [26, 152, 80] },
] as const;

export function scoreColor(value: number) {
  const score = Math.max(1, Math.min(100, value));
  const upperIndex = scoreStops.findIndex((stop) => stop.score >= score);
  const lower = scoreStops[Math.max(0, upperIndex - 1)];
  const upper = scoreStops[Math.max(0, upperIndex)];
  const fraction = upper.score === lower.score ? 0 : (score - lower.score) / (upper.score - lower.score);
  const channels = lower.color.map((channel, index) =>
    Math.round(channel + (upper.color[index] - channel) * fraction));
  return `#${channels.map((channel) => channel.toString(16).padStart(2, '0')).join('')}`;
}

export function scoreBand(region: Region): keyof typeof mapColors {
  if (region.score === null) return 'unknown';
  if (region.constraint_status === 'incompatible') return 'excluded';
  if (region.score >= 75) return 'high';
  if (region.score >= 50) return 'medium';
  return 'low';
}

const coverageReasons: Record<string, string> = {
  absent: 'Dato ausente',
  out_of_coverage: 'Locatan no tiene cobertura',
  licence_restricted: 'Locatan no proporciona un valor utilizable para esta fuente',
  failed: 'Falló la consulta',
  stale: 'Dato fuera del periodo de vigencia',
  insufficient_coverage: 'Superficie con datos insuficiente',
  unmapped: 'Locatan no ofrece un dato regional equivalente en el catálogo verificado',
  invalid: 'Dato descartado por calidad',
  mixed_sources_or_periods: 'Fuentes o periodos incompatibles',
  no_samples: 'Sin puntos de muestreo',
  missing_source: 'Respuesta sin fuente',
  missing_source_url: 'Respuesta sin enlace a la fuente',
  missing_fetched_at: 'Respuesta sin fecha de consulta',
  missing_vintage: 'Respuesta sin fecha del dato',
  invalid_response: 'Respuesta incompatible',
  invalid_value: 'Valor incompleto o fuera de rango',
  invalid_vintage: 'Fecha del dato incompatible',
  future_dated: 'Dato fechado en el futuro',
  fetch_error_network: 'Error de red al consultar Locatan',
  fetch_error_timeout: 'Tiempo de espera agotado al consultar Locatan',
  fetch_error_not_sent: 'El lote quedó en cola y no se envió',
  outside_sample_coverage: 'Locatan marcó todos los puntos muestreados fuera de cobertura',
  outside_provider_coverage: 'Región fuera de la cobertura publicada para este indicador',
  free_tier_unavailable: 'Indicador fuera de la capa gratuita de Locatan',
  cache_pending: 'Pendiente de descarga en segundo plano',
  fetch_error_missing_result: 'Locatan omitió el resultado',
  fetch_error_point: 'Falló la consulta de un punto',
  fetch_error_invalid_response: 'Respuesta de lote incompatible',
};

export function coverageReason(status: string, flags: string[]) {
  const reasons = [status, ...flags].filter((key) => key in coverageReasons);
  const httpErrors = flags.filter((key) => key.startsWith('fetch_error_http_'))
    .map((key) => `Error HTTP ${key.slice('fetch_error_http_'.length)} de Locatan`);
  if (status === 'failed' && (reasons.length > 1 || httpErrors.length)) reasons.shift();
  return [...new Set([...reasons.map((key) => coverageReasons[key]), ...httpErrors])].join(' · ') || status;
}

export type MapTooltipData = {
  title: string;
  code: string;
  meta?: string;
};

export function formatMapTooltip(
  name: string,
  regionId: string,
  region?: Region,
  coverage?: RegionCoverage,
  colorMode: MapColorMode = 'global',
): MapTooltipData {
  if (region) {
    if (region.constraint_status === 'incompatible') {
      return {
        title: name,
        code: regionId,
        meta: region.score !== null ? `${format(region.score)} / 100 · Incompatible` : 'Incompatible',
      };
    }
    if (colorMode === 'sustainability') {
      return {
        title: name,
        code: regionId,
        meta: region.sustainability_score != null ? `🌱 ${format(region.sustainability_score)} / 100` : 'Sin puntuación',
      };
    }
    return {
      title: name,
      code: regionId,
      meta: region.score !== null ? `${format(region.score)} / 100` : 'Sin puntuación',
    };
  }
  if (coverage) {
    return {
      title: name,
      code: regionId,
      meta: coverage.eligible ? 'Evaluable' : 'Datos insuficientes',
    };
  }
  return { title: name, code: regionId };
}

export type RegionLoadIssue = {
  metricId: string;
  label: string;
  reason: string;
};

export function collectLoadIssues(
  selected: Region,
  detail: Detail | undefined,
  labelsByMetric: ReadonlyMap<string, string>,
  fallbackDiagnostics: string[] = [],
): RegionLoadIssue[] {
  const byMetric = new Map<string, { status: string; reasons: string[] }>();
  const rawDiagnostics = detail?.coverage_diagnostics ?? selected.coverage_diagnostics ?? fallbackDiagnostics;

  for (const diagnostic of rawDiagnostics) {
    const [metricId, status, reason] = diagnostic.split(':');
    if (!metricId || !status || !reason) continue;
    const entry = byMetric.get(metricId) ?? { status, reasons: [] };
    if (!entry.reasons.includes(reason)) entry.reasons.push(reason);
    byMetric.set(metricId, entry);
  }

  for (const metric of detail?.metrics ?? []) {
    if (metric.raw_value == null && metric.status !== 'ok' && !byMetric.has(metric.metric_id)) {
      byMetric.set(metric.metric_id, { status: metric.status, reasons: [...metric.quality_flags] });
    }
  }

  if (!detail) {
    for (const metricId of selected.missing_metrics ?? []) {
      if (!byMetric.has(metricId)) {
        byMetric.set(metricId, { status: 'absent', reasons: [] });
      }
    }
  }

  return [...byMetric.entries()].map(([metricId, { status, reasons }]) => ({
    metricId,
    label: labelsByMetric.get(metricId) ?? metricId,
    reason: coverageReason(status, reasons),
  }));
}

export function toggleRegion(regions: string[], id: string): string[] {
  if (regions.includes(id)) return regions.filter((region) => region !== id);
  return regions.length < 3 ? [...regions, id] : regions;
}

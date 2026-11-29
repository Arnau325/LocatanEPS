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
  absent: 'No hay datos disponibles',
  out_of_coverage: 'La fuente no cubre esta zona',
  licence_restricted: 'La fuente no ofrece este dato para el análisis',
  failed: 'No se pudo obtener el dato',
  stale: 'El dato está desactualizado',
  insufficient_coverage: 'Hay datos para una parte demasiado pequeña de la zona',
  unmapped: 'No hay una fuente disponible para este indicador',
  invalid: 'El dato no reúne la calidad necesaria',
  mixed_sources_or_periods: 'Los datos de distintas fuentes o fechas no se pueden comparar',
  no_samples: 'No hay puntos de medición en esta zona',
  missing_source: 'El dato no identifica su fuente',
  missing_source_url: 'La fuente no se puede consultar',
  missing_fetched_at: 'No se conoce la fecha de consulta',
  missing_vintage: 'No se conoce la fecha del dato',
  invalid_response: 'No se pudo usar el dato recibido',
  invalid_value: 'El valor está incompleto o fuera del rango esperado',
  invalid_vintage: 'La fecha del dato no es válida',
  future_dated: 'La fecha del dato es posterior a la del análisis',
  fetch_error_network: 'No se pudo conectar con la fuente',
  fetch_error_timeout: 'La fuente tardó demasiado en responder',
  fetch_error_not_sent: 'Datos pendientes de consulta',
  outside_sample_coverage: 'La fuente no cubre los puntos consultados en esta zona',
  outside_provider_coverage: 'La fuente no cubre esta zona',
  free_tier_unavailable: 'La fuente no ofrece este dato para el análisis',
  cache_pending: 'Buscando datos',
  fetch_error_missing_result: 'La fuente no devolvió el dato',
  fetch_error_point: 'No se pudo obtener el dato en uno o más puntos',
  fetch_error_invalid_response: 'No se pudo usar el dato recibido',
};

export function coverageReason(status: string, flags: string[]) {
  const describe = (key: string) => key.startsWith('fetch_error_http_')
    ? coverageReasons.failed
    : Object.hasOwn(coverageReasons, key) ? coverageReasons[key] : undefined;
  const messages = flags.flatMap((key) => {
    const description = describe(key);
    return key !== status && description ? [description] : [];
  });
  return [...new Set(messages)].join(' · ') || describe(status) || coverageReasons.absent;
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
    label: labelsByMetric.get(metricId) ?? 'Otro indicador',
    reason: coverageReason(status, reasons),
  }));
}

export function toggleRegion(regions: string[], id: string): string[] {
  if (regions.includes(id)) return regions.filter((region) => region !== id);
  return regions.length < 3 ? [...regions, id] : regions;
}

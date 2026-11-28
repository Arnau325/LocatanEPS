import type { Region } from './api/client';

export const format = (value: number | null | undefined, maximumFractionDigits = 1) =>
  value == null ? '—' : new Intl.NumberFormat('es-ES', { maximumFractionDigits }).format(value);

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

export function toggleRegion(regions: string[], id: string): string[] {
  if (regions.includes(id)) return regions.filter((region) => region !== id);
  return regions.length < 3 ? [...regions, id] : regions;
}

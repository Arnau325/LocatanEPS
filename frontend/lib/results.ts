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
  excluded: '#a0a3b4',
  unverified: '#7964a1',
  idle: '#bacdd5',
};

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
  unmapped: 'Indicador pendiente de integrar',
  invalid: 'Dato descartado por calidad',
  mixed_sources_or_periods: 'Fuentes o periodos incompatibles',
  no_samples: 'Sin puntos de muestreo',
};

export function coverageReason(status: string, flags: string[]) {
  const reasons = [status, ...flags].filter((key) => key in coverageReasons);
  if (status === 'failed' && flags.includes('invalid')) reasons.shift();
  return [...new Set(reasons.map((key) => coverageReasons[key]))].join(' · ') || status;
}

export function toggleRegion(regions: string[], id: string): string[] {
  if (regions.includes(id)) return regions.filter((region) => region !== id);
  return regions.length < 3 ? [...regions, id] : regions;
}

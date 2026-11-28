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
  if (region.constraint_status === 'incompatible') return 'excluded';
  if (region.score === null) return 'unknown';
  if (region.score >= 75) return 'high';
  if (region.score >= 50) return 'medium';
  return 'low';
}

export function toggleRegion(regions: string[], id: string): string[] {
  if (regions.includes(id)) return regions.filter((region) => region !== id);
  return regions.length < 3 ? [...regions, id] : regions;
}

import { describe, expect, it } from 'vitest';
import { format, scoreBand, toggleRegion } from '../lib/results';
import type { Region } from '../lib/api/client';

const result: Region = {
  region_id: 'ES51', name: 'Cataluña', country_code: 'ES', rank: 1, score: 75,
  operational_score: 76, sustainability_score: 70.3, sustainability_weight: 0.175,
  score_min: 75, score_max: 75, data_coverage: 1, constraint_status: 'compatible',
  status: 'complete', missing_metrics: [], warnings: [],
};

describe('visualización de resultados', () => {
  it('aplica los tres umbrales con valores decimales', () => {
    expect([49.9, 50, 74.9, 75].map((score) => scoreBand({ ...result, score })))
      .toEqual(['low', 'medium', 'medium', 'high']);
  });

  it('distingue la falta de datos, cero y el incumplimiento', () => {
    expect(scoreBand({ ...result, score: null })).toBe('unknown');
    expect(format(null)).toBe('—');
    expect(format(0)).toBe('0');
    expect(scoreBand({ ...result, constraint_status: 'incompatible' })).toBe('excluded');
  });

  it('limita el comparador a tres selecciones y permite retirar cualquiera', () => {
    expect(toggleRegion(['a', 'b'], 'c')).toEqual(['a', 'b', 'c']);
    expect(toggleRegion(['a', 'b', 'c'], 'd')).toEqual(['a', 'b', 'c']);
    expect(toggleRegion(['a', 'b', 'c'], 'b')).toEqual(['a', 'c']);
  });
});

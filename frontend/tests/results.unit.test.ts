import { describe, expect, it } from 'vitest';
import { collectLoadIssues, format, formatMapTooltip, scoreBand, toggleRegion } from '../lib/results';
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

  it('mantiene el tooltip del mapa conciso y nunca incluye errores de carga', () => {
    const regionWithLoadErrors: Region = {
      ...result,
      score: 68.4,
      coverage_diagnostics: [
        'grid_substation_distance:failed:fetch_error_timeout',
        'wind_speed_100m:absent:out_of_coverage',
      ],
    };
    const globalTip = formatMapTooltip('Cataluña', 'ES51', regionWithLoadErrors, undefined, 'global');
    expect(globalTip).toEqual({
      title: 'Cataluña',
      code: 'ES51',
      meta: '68,4 / 100',
    });
    expect(JSON.stringify(globalTip)).not.toContain('fetch_error');
    expect(JSON.stringify(globalTip)).not.toContain('Tiempo de espera');

    const sustTip = formatMapTooltip('Cataluña', 'ES51', regionWithLoadErrors, undefined, 'sustainability');
    expect(sustTip.meta).toBe('🌱 70,3 / 100');
  });

  it('recopila errores de carga y datos faltantes para el panel de detalles en NUTS 2 y NUTS 3', () => {
    const labels = new Map([
      ['grid_substation_distance', 'Distancia a subestaciones'],
      ['wind_speed_100m', 'Potencial eólico a 100 m'],
    ]);
    const regionWithErrors: Region = {
      ...result,
      coverage_diagnostics: [
        'grid_substation_distance:failed:fetch_error_timeout',
        'wind_speed_100m:absent:out_of_coverage',
      ],
    };
    const issues = collectLoadIssues(regionWithErrors, undefined, labels);
    expect(issues).toEqual([
      {
        metricId: 'grid_substation_distance',
        label: 'Distancia a subestaciones',
        reason: 'Tiempo de espera agotado al consultar Locatan',
      },
      {
        metricId: 'wind_speed_100m',
        label: 'Potencial eólico a 100 m',
        reason: 'Dato ausente · Locatan no tiene cobertura',
      },
    ]);
  });
});

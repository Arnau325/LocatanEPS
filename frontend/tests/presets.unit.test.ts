import { describe, expect, it } from 'vitest';
import { defaultAnswers, resolveEffectiveConfiguration } from '../lib/presets';
import type { Profile } from '../lib/api/client';

const sampleProfile: Profile = {
  id: 'factory',
  sector: 'industrial',
  name: 'Planta industrial',
  description: 'Perfil de prueba',
  version: '2.1.0',
  default_subtype_id: 'food_beverage',
  criteria: [
    {
      metric_id: 'road_access_distance_km',
      weight: 82.5,
      tier: 'primary',
      pillar: 'operational',
      is_hypothesis: true,
      label: 'Distancia a vías principales',
      description: 'Desc',
      category: 'accessibility',
      unit: 'km',
      direction: 'minimize',
      valid_min: 0,
      valid_max: 500,
      utility_type: 'linear',
      utility_min: 2,
      utility_max: 40,
      aggregation: 'weighted_median',
      availability: 'validated',
      proxy: null,
    },
    {
      metric_id: 'wind_capacity_factor_pct',
      weight: 17.5,
      tier: 'secondary',
      pillar: 'sustainability',
      is_hypothesis: true,
      label: 'Factor de capacidad eólica',
      description: 'Desc',
      category: 'energy',
      unit: '%',
      direction: 'maximize',
      valid_min: 0,
      valid_max: 100,
      utility_type: 'linear',
      utility_min: 15,
      utility_max: 45,
      aggregation: 'weighted_median',
      availability: 'validated',
      proxy: null,
    },
  ],
  allowed_constraints: [],
  subtypes: [
    {
      id: 'food_beverage',
      name: 'Agroalimentaria',
      description: 'Subtipo alimentario',
      business_objective: 'Objetivo',
      operational_needs: [],
      essential_requirements: [],
      key_preferences: [],
      criteria: [
        {
          metric_id: 'road_access_distance_km',
          weight: 82.5,
          tier: 'primary',
          pillar: 'operational',
          is_hypothesis: true,
          label: 'Distancia a vías principales',
          description: 'Desc',
          category: 'accessibility',
          unit: 'km',
          direction: 'minimize',
          valid_min: 0,
          valid_max: 500,
          utility_type: 'linear',
          utility_min: 2,
          utility_max: 40,
          aggregation: 'weighted_median',
          availability: 'validated',
          proxy: null,
        },
        {
          metric_id: 'domestic_water_use_per_capita',
          weight: 17.5,
          tier: 'secondary',
          pillar: 'sustainability',
          is_hypothesis: true,
          label: 'Consumo doméstico de agua por habitante',
          description: 'Desc',
          category: 'environment',
          unit: 'L/persona/día',
          direction: 'minimize',
          valid_min: 0,
          valid_max: 2000,
          utility_type: 'linear',
          utility_min: 80,
          utility_max: 220,
          aggregation: 'weighted_median',
          availability: 'validated',
          proxy: null,
        },
      ],
      allowed_constraints: [
        {
          metric_id: 'nearby_grid_demand_capacity_mw',
          label: 'Capacidad eléctrica del nodo cercano',
          description: 'Potencia firme',
          unit: 'MW',
          operators: ['gte'],
          scope: 'region',
          valid_min: 0,
          valid_max: 10000,
        },
        {
          metric_id: 'road_access_distance_km',
          label: 'Distancia a vías principales',
          description: 'Distancia viaria',
          unit: 'km',
          operators: ['lte'],
          scope: 'region',
          valid_min: 0,
          valid_max: 500,
        },
      ],
      warnings: [],
    },
  ],
  questionnaire: [
    {
      id: 'power_demand_mw',
      prompt: 'Potencia requerida',
      impact_explanation: 'Sube peso desde 25 MW',
      question_type: 'number',
      target_constraint_metric: 'nearby_grid_demand_capacity_mw',
      target_operator: 'gte',
      unit: 'MW',
      threshold_rules: [
        { min_value: 25, weight_deltas: { domestic_water_use_per_capita: 5 } },
      ],
    },
    {
      id: 'logistics_urgency',
      prompt: 'Modelo logístico',
      impact_explanation: 'Ajusta acceso viario',
      question_type: 'select',
      default_option_id: 'standard',
      options: [
        { id: 'standard', label: 'Estándar' },
        {
          id: 'jit',
          label: 'Just-in-Time',
          weight_deltas: { road_access_distance_km: 10 },
          constraints: [{ metric_id: 'road_access_distance_km', operator: 'lte', value: 15, unit: 'km' }],
        },
      ],
    },
  ],
};

describe('resolución guiada de subtipos, sostenibilidad ON/OFF y overrides manuales', () => {
  it('mantiene el reparto 82,5 % / 17,5 % por defecto y permite desactivar sostenibilidad', () => {
    const initialAnswers = defaultAnswers(sampleProfile, 'food_beverage');
    expect(initialAnswers).toEqual({ power_demand_mw: '', logistics_urgency: 'standard' });

    const baselineOn = resolveEffectiveConfiguration(sampleProfile, 'food_beverage', initialAnswers, {}, {}, true);
    expect(baselineOn.sustainabilityEnabled).toBe(true);
    expect(baselineOn.operationalSharePct).toBeCloseTo(82.5);
    expect(baselineOn.sustainabilitySharePct).toBeCloseTo(17.5);
    expect(baselineOn.weights.domestic_water_use_per_capita).toBe(17.5);

    const baselineOff = resolveEffectiveConfiguration(sampleProfile, 'food_beverage', initialAnswers, {}, {}, false);
    expect(baselineOff.sustainabilityEnabled).toBe(false);
    expect(baselineOff.operationalSharePct).toBeCloseTo(100);
    expect(baselineOff.sustainabilitySharePct).toBeCloseTo(0);
    expect(baselineOff.weights.domestic_water_use_per_capita).toBe(0);
    expect(baselineOff.weights.road_access_distance_km).toBe(82.5);
  });

  it('aplica el cuestionario y preserva los overrides manuales al cambiar otras respuestas', () => {
    const step1 = resolveEffectiveConfiguration(
      sampleProfile,
      'food_beverage',
      { power_demand_mw: '30', logistics_urgency: 'standard' },
      { road_access_distance_km: 50 },
      {},
      true,
    );
    expect(step1.weights.domestic_water_use_per_capita).toBe(22.5);
    expect(step1.weights.road_access_distance_km).toBe(50);
    expect(step1.constraintsPayload).toEqual([
      { metric_id: 'nearby_grid_demand_capacity_mw', operator: 'gte', value: 30, unit: 'MW' },
    ]);

    const step2 = resolveEffectiveConfiguration(
      sampleProfile,
      'food_beverage',
      { power_demand_mw: '30', logistics_urgency: 'jit' },
      { road_access_distance_km: 50 },
      {},
      true,
    );
    expect(step2.questionnaireWeights.road_access_distance_km).toBe(92.5);
    expect(step2.weights.road_access_distance_km).toBe(50);
    expect(step2.constraintsPayload).toHaveLength(2);
  });
});

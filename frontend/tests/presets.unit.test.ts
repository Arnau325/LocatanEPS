import { describe, expect, it } from 'vitest';
import { defaultAnswers, resolveEffectiveConfiguration } from '../lib/presets';
import type { Profile } from '../lib/api/client';

const sampleProfile: Profile = {
  id: 'factory',
  sector: 'industrial',
  name: 'Planta industrial',
  description: 'Perfil de prueba',
  version: '2.0.0',
  default_subtype_id: 'food_beverage',
  criteria: [
    {
      metric_id: 'road_access_distance_km',
      weight: 50,
      tier: 'primary',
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
      availability: 'fixture_only',
      proxy: null,
    },
    {
      metric_id: 'water_stress_index',
      weight: 50,
      tier: 'primary',
      is_hypothesis: true,
      label: 'Índice de estrés hídrico',
      description: 'Desc',
      category: 'environment',
      unit: '%',
      direction: 'minimize',
      valid_min: 0,
      valid_max: 100,
      utility_type: 'linear',
      utility_min: 5,
      utility_max: 60,
      aggregation: 'regional_total',
      availability: 'fixture_only',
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
          metric_id: 'water_stress_index',
          weight: 60,
          tier: 'primary',
      is_hypothesis: true,
          label: 'Índice de estrés hídrico',
          description: 'Desc',
          category: 'environment',
          unit: '%',
          direction: 'minimize',
          valid_min: 0,
          valid_max: 100,
          utility_type: 'linear',
          utility_min: 5,
          utility_max: 60,
          aggregation: 'regional_total',
          availability: 'fixture_only',
          proxy: null,
        },
        {
          metric_id: 'road_access_distance_km',
          weight: 40,
          tier: 'primary',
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
          availability: 'fixture_only',
          proxy: null,
        },
      ],
      allowed_constraints: [
        {
          metric_id: 'water_demand_m3_day',
          label: 'Caudal de agua garantizado en parcela',
          description: 'Caudal diario',
          unit: 'm³/día',
          operators: ['gte'],
          scope: 'site',
          valid_min: 0,
          valid_max: 500000,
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
      id: 'water_consumption_m3_day',
      prompt: 'Consumo diario de agua',
      impact_explanation: 'Sube peso hídrico desde 1000 m³/día',
      question_type: 'number',
      target_constraint_metric: 'water_demand_m3_day',
      target_operator: 'gte',
      unit: 'm³/día',
      threshold_rules: [
        { min_value: 1000, weight_deltas: { water_stress_index: 15 } },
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

describe('resolución guiada de subtipos, cuestionario y overrides manuales', () => {
  it('aplica el cuestionario y preserva los overrides manuales al cambiar otras respuestas', () => {
    const initialAnswers = defaultAnswers(sampleProfile, 'food_beverage');
    expect(initialAnswers).toEqual({ water_consumption_m3_day: '', logistics_urgency: 'standard' });

    const step1 = resolveEffectiveConfiguration(
      sampleProfile,
      'food_beverage',
      { water_consumption_m3_day: '1200', logistics_urgency: 'standard' },
      { road_access_distance_km: 25 },
      {},
    );
    expect(step1.weights.water_stress_index).toBe(75);
    expect(step1.weights.road_access_distance_km).toBe(25);
    expect(step1.constraintsPayload).toEqual([
      { metric_id: 'water_demand_m3_day', operator: 'gte', value: 1200, unit: 'm³/día' },
    ]);

    // Si cambia otra pregunta del cuestionario, el override manual en road_access_distance_km se respeta
    const step2 = resolveEffectiveConfiguration(
      sampleProfile,
      'food_beverage',
      { water_consumption_m3_day: '1200', logistics_urgency: 'jit' },
      { road_access_distance_km: 25 },
      {},
    );
    expect(step2.questionnaireWeights.road_access_distance_km).toBe(50);
    expect(step2.weights.road_access_distance_km).toBe(25);
    expect(step2.constraintsPayload).toHaveLength(2);
  });
});

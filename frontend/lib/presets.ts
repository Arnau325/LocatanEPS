import type { AnalysisRequest, ConstraintDef, Criterion, Profile, ProfileQuestion, Subtype } from './api/client';

export type AnswerDraft = Record<string, string>;
export type ConstraintDraft = Record<string, string>;

export type ActivePresetModel = {
  subtype: Subtype | null;
  criteria: Criterion[];
  allowedConstraints: ConstraintDef[];
  businessObjective: string;
  operationalNeeds: string[];
  essentialRequirements: string[];
  keyPreferences: string[];
  warnings: string[];
};

export type EffectiveConfiguration = {
  model: ActivePresetModel;
  sustainabilityEnabled: boolean;
  operationalSharePct: number;
  sustainabilitySharePct: number;
  applicableQuestions: ProfileQuestion[];
  questionnaireWeights: Record<string, number>;
  questionnaireConstraints: Record<string, { operator: 'gte' | 'lte'; value: number; unit: string }>;
  activeEffects: string[];
  weights: Record<string, number>;
  constraintValues: Record<string, string>;
  constraintsPayload: NonNullable<AnalysisRequest['constraints']>;
  answersPayload: Record<string, string | number>;
};

export function resolveActiveModel(profile: Profile, subtypeId: string | null): ActivePresetModel {
  const subtype = subtypeId ? (profile.subtypes ?? []).find((item) => item.id === subtypeId) ?? null : null;
  if (subtype) {
    return {
      subtype,
      criteria: subtype.criteria,
      allowedConstraints: subtype.allowed_constraints,
      businessObjective: subtype.business_objective,
      operationalNeeds: subtype.operational_needs,
      essentialRequirements: subtype.essential_requirements,
      keyPreferences: subtype.key_preferences,
      warnings: [...new Set([...(profile.warnings ?? []), ...subtype.warnings])],
    };
  }
  return {
    subtype: null,
    criteria: profile.criteria,
    allowedConstraints: profile.allowed_constraints,
    businessObjective: profile.business_objective ?? profile.description,
    operationalNeeds: profile.operational_needs ?? [],
    essentialRequirements: profile.essential_requirements ?? [],
    keyPreferences: profile.key_preferences ?? [],
    warnings: profile.warnings ?? [],
  };
}

export function applicableQuestions(profile: Profile, subtypeId: string | null): ProfileQuestion[] {
  return (profile.questionnaire ?? []).filter((question) => {
    const scope = question.applies_to_subtypes ?? [];
    return !subtypeId || scope.length === 0 || scope.includes(subtypeId);
  });
}

export function defaultAnswers(profile: Profile, subtypeId: string | null): AnswerDraft {
  const draft: AnswerDraft = {};
  for (const question of applicableQuestions(profile, subtypeId)) {
    if (question.question_type === 'select' && question.default_option_id) {
      draft[question.id] = question.default_option_id;
    } else {
      draft[question.id] = '';
    }
  }
  return draft;
}

export function resolveEffectiveConfiguration(
  profile: Profile,
  subtypeId: string | null,
  answers: AnswerDraft,
  manualWeights: Record<string, number>,
  manualConstraints: ConstraintDraft,
  sustainabilityEnabled = true,
): EffectiveConfiguration {
  const model = resolveActiveModel(profile, subtypeId);
  const questions = applicableQuestions(profile, subtypeId);
  const criteriaLabels = Object.fromEntries(model.criteria.map((item) => [item.metric_id, item.label]));
  const constraintDefsByMetric = Object.fromEntries(model.allowedConstraints.map((item) => [item.metric_id, item]));

  const questionnaireWeights: Record<string, number> = Object.fromEntries(
    model.criteria.map((item) => [item.metric_id, item.weight]),
  );
  const questionnaireConstraints: Record<string, { operator: 'gte' | 'lte'; value: number; unit: string }> = {};
  const activeEffects: string[] = [];
  const answersPayload: Record<string, string | number> = {};

  for (const question of questions) {
    const raw = (answers[question.id] ?? '').trim();
    if (!raw) continue;

    if (question.question_type === 'select') {
      const option = (question.options ?? []).find((candidate) => candidate.id === raw);
      if (!option) continue;
      answersPayload[question.id] = option.id;
      const isDefault = option.id === question.default_option_id;
      const deltaNotes: string[] = [];
      for (const [metricId, delta] of Object.entries(option.weight_deltas ?? {})) {
        if (metricId in questionnaireWeights) {
          questionnaireWeights[metricId] = Math.max(0, questionnaireWeights[metricId] + delta);
          if (delta !== 0) {
            deltaNotes.push(`${delta > 0 ? '+' : ''}${delta} pt en ${criteriaLabels[metricId] ?? metricId}`);
          }
        }
      }
      for (const item of option.constraints ?? []) {
        const cdef = constraintDefsByMetric[item.metric_id];
        if (cdef && cdef.operators.includes(item.operator)) {
          questionnaireConstraints[item.metric_id] = {
            operator: item.operator,
            value: item.value,
            unit: item.unit,
          };
          deltaNotes.push(`${cdef.label} ${item.operator === 'gte' ? '≥' : '≤'} ${item.value} ${item.unit}`);
        }
      }
      if (!isDefault && deltaNotes.length > 0) {
        activeEffects.push(`${option.label}: ${deltaNotes.join(' · ')}`);
      }
    } else {
      const parsed = Number(raw);
      if (!Number.isFinite(parsed) || parsed <= 0) continue;
      const targetMetric = question.target_constraint_metric;
      const targetOp = question.target_operator;
      if (!targetMetric || !targetOp) continue;
      const cdef = constraintDefsByMetric[targetMetric];
      if (!cdef) continue;
      const clamped = Math.min(cdef.valid_max, Math.max(cdef.valid_min, parsed));
      answersPayload[question.id] = clamped;
      if (cdef.operators.includes(targetOp)) {
        questionnaireConstraints[targetMetric] = {
          operator: targetOp,
          value: clamped,
          unit: cdef.unit,
        };
      }
      const ruleNotes = [`${cdef.label} ${targetOp === 'gte' ? '≥' : '≤'} ${clamped} ${cdef.unit}`];
      for (const rule of question.threshold_rules ?? []) {
        if (clamped >= rule.min_value) {
          for (const [metricId, delta] of Object.entries(rule.weight_deltas ?? {})) {
            if (metricId in questionnaireWeights) {
              questionnaireWeights[metricId] = Math.max(0, questionnaireWeights[metricId] + delta);
              ruleNotes.push(`${delta > 0 ? '+' : ''}${delta} pt en ${criteriaLabels[metricId] ?? metricId}`);
            }
          }
        }
      }
      activeEffects.push(ruleNotes.join(' · '));
    }
  }

  if (!sustainabilityEnabled) {
    for (const item of model.criteria) {
      if ((item.pillar ?? 'operational') === 'sustainability') {
        questionnaireWeights[item.metric_id] = 0;
      }
    }
  }

  const weights: Record<string, number> = {};
  let totalWeight = 0;
  let sustWeight = 0;
  for (const item of model.criteria) {
    const resolvedWeight = item.metric_id in manualWeights
      ? manualWeights[item.metric_id]
      : questionnaireWeights[item.metric_id];
    weights[item.metric_id] = resolvedWeight;
    totalWeight += resolvedWeight;
    if ((item.pillar ?? 'operational') === 'sustainability') {
      sustWeight += resolvedWeight;
    }
  }
  const sustainabilitySharePct = totalWeight > 0 ? (sustWeight / totalWeight) * 100 : 0;
  const operationalSharePct = totalWeight > 0 ? ((totalWeight - sustWeight) / totalWeight) * 100 : 0;

  const constraintValues: Record<string, string> = {};
  const constraintsPayload: NonNullable<AnalysisRequest['constraints']> = [];

  for (const item of model.allowedConstraints) {
    const hasManual = Object.prototype.hasOwnProperty.call(manualConstraints, item.metric_id);
    const derived = questionnaireConstraints[item.metric_id];
    const textValue = hasManual
      ? manualConstraints[item.metric_id]
      : derived !== undefined
        ? String(derived.value)
        : '';
    constraintValues[item.metric_id] = textValue;

    const trimmed = textValue.trim();
    if (trimmed !== '') {
      const numeric = Number(trimmed);
      if (Number.isFinite(numeric)) {
        const op = !hasManual && derived ? derived.operator : item.operators[0];
        constraintsPayload.push({
          metric_id: item.metric_id,
          operator: op,
          value: numeric,
          unit: item.unit,
        });
      }
    }
  }

  return {
    model,
    sustainabilityEnabled,
    operationalSharePct,
    sustainabilitySharePct,
    applicableQuestions: questions,
    questionnaireWeights,
    questionnaireConstraints,
    activeEffects,
    weights,
    constraintValues,
    constraintsPayload,
    answersPayload,
  };
}

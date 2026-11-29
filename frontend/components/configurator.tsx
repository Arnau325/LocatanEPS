import { useRef, useState } from 'react';
import { ArrowRight, BookOpen, CheckCircle2, ClipboardList, Layers, Leaf, RotateCcw, ShieldBan, SlidersHorizontal, Sparkles, TriangleAlert } from 'lucide-react';
import { api, type AlternativePreset, type ConstraintDef, type Coverage, type NutsLevel, type Profile, type ProfileQuestion, type RequirementProposal, type Territory } from '../lib/api/client';
import type { AnswerDraft, ConstraintDraft, EffectiveConfiguration } from '../lib/presets';
import { format, percent } from '../lib/results';

const operatorLabel = { gte: 'mín. ≥', lte: 'máx. ≤' };
const directionLabel = { maximize: '↑ Más es mejor', minimize: '↓ Menos es mejor' };
const sectorNames: Record<string, string> = {
  industrial: 'Industrial',
  technology: 'Tecnología e I+D',
  tourism: 'Turismo y ocio',
  custom: 'Modo libre',
};
const confidenceLabels: Record<RequirementProposal['confidence'], string> = {
  high: 'Confianza alta',
  medium: 'Confianza media',
  low: 'Confianza baja',
};

const advisorExamples = [
  'Planta alimentaria láctea con cadena de frío, energía renovable y salida directa a autovía',
  'Centro de datos hyperscale de 0.08 GW sin consumo de agua ni aeropuerto cercano, a menos de 20 minutos de autovía',
  'Hotel y resort vacacional sostenible con acceso en tren y aeropuerto a menos de 60 km',
  'Hub logístico de distribución con corredor ferroviario intermodal y 10 MW para camiones eléctricos',
  'Centro de I+D biotecnológico con laboratorio experimental y aeropuerto cercano',
  'Fábrica de envases junto a autopista, ignora la sostenibilidad y las energías renovables',
];

function QuestionField({ question, value, onChange }: {
  question: ProfileQuestion;
  value: string;
  onChange: (next: string) => void;
}) {
  if (question.question_type === 'select') {
    const selectedOption = (question.options ?? []).find((opt) => opt.id === value);
    return (
      <div className="question-card">
        <label className="question-label">
          <span>{question.prompt}</span>
          <select value={value} onChange={(event) => onChange(event.target.value)}>
            {(question.options ?? []).map((opt) => (
              <option key={opt.id} value={opt.id}>{opt.label}</option>
            ))}
          </select>
        </label>
        {selectedOption?.description && <small className="question-hint">{selectedOption.description}</small>}
        <small className="question-impact">{question.impact_explanation}</small>
      </div>
    );
  }

  return (
    <div className="question-card">
      <label className="question-number-row">
        <span className="question-prompt">{question.prompt}</span>
        <span className="threshold">
          <input
            type="number"
            min={question.min_value ?? 0}
            max={question.max_value ?? undefined}
            step="any"
            value={value}
            placeholder={question.placeholder ?? 'Opcional'}
            onChange={(event) => onChange(event.target.value)}
          />
          {question.unit && <span>{question.unit}</span>}
        </span>
      </label>
      {question.help_text && <small className="question-hint">{question.help_text}</small>}
      <small className="question-impact">{question.impact_explanation}</small>
    </div>
  );
}

function ConstraintField({ item, value, isManual, isFromQuestionnaire, change, resetManual }: {
  item: ConstraintDef;
  value: string;
  isManual: boolean;
  isFromQuestionnaire: boolean;
  change: (value: string) => void;
  resetManual: () => void;
}) {
  const scopeText = item.scope === 'site'
    ? 'Verificación local en parcela'
    : `Indicador regional (${item.valid_min}–${item.valid_max} ${item.unit})`;

  return (
    <div className="constraint-field">
      <span className="field-title">
        {item.label}
        {isManual && (
          <span className="origin-badge manual">
            Ajustado manualmente
            <button type="button" className="badge-reset" title="Restablecer al cuestionario" aria-label={`Restablecer ${item.label}`} onClick={resetManual}>↺</button>
          </span>
        )}
        {!isManual && isFromQuestionnaire && <span className="origin-badge guided">Cuestionario</span>}
      </span>
      <span className="threshold">
        <span>{operatorLabel[item.operators[0]]}</span>
        <input
          type="number"
          min={item.valid_min}
          max={item.valid_max}
          step="any"
          value={value}
          aria-label={item.label}
          onChange={(event) => change(event.target.value)}
          placeholder={item.recommended_threshold != null ? `Ej. ${item.recommended_threshold}` : '—'}
        />
        <span>{item.unit}</span>
      </span>
      <small className="field-hint">
        {item.rationale ?? item.description} · {scopeText}
      </small>
    </div>
  );
}

export type ProposalSelection = {
  profileId: string;
  subtypeId: string | null;
  sustainabilityEnabled: boolean;
  answers: Record<string, string | number>;
  weights: Record<string, number>;
  constraints: RequirementProposal['suggested_constraints'];
};

type Props = {
  profiles: Profile[];
  profile: Profile;
  subtypeId: string | null;
  sustainabilityEnabled: boolean;
  answers: AnswerDraft;
  manualWeights: Record<string, number>;
  manualConstraints: ConstraintDraft;
  effective: EffectiveConfiguration;
  territory?: Territory;
  territories: Territory[];
  level: NutsLevel;
  coverage?: Coverage;
  coverageLoading: boolean;
  canAnalyze: boolean;
  live: boolean;
  busy: boolean;
  hasAnalysis: boolean;
  pickProfile: (profile: Profile) => void;
  pickSubtype: (subtypeId: string | null) => void;
  toggleSustainability: (enabled: boolean) => void;
  pickTerritory: (id: string) => void;
  pickLevel: (level: NutsLevel) => void;
  updateAnswer: (questionId: string, value: string) => void;
  resetAnswers: () => void;
  setManualWeight: (metricId: string, weight: number) => void;
  clearManualWeight: (metricId: string) => void;
  setManualConstraint: (metricId: string, value: string) => void;
  clearManualConstraint: (metricId: string) => void;
  resetAllManualOverrides: () => void;
  applyProposal: (selection: ProposalSelection) => void;
  run: () => void;
};

export function Configurator({
  profiles, profile, subtypeId, sustainabilityEnabled, answers, manualWeights, manualConstraints, effective,
  territory, territories, level, coverage, coverageLoading, canAnalyze, live, busy, hasAnalysis,
  pickProfile, pickSubtype, toggleSustainability, pickTerritory, pickLevel, updateAnswer, resetAnswers,
  setManualWeight, clearManualWeight, setManualConstraint, clearManualConstraint,
  resetAllManualOverrides, applyProposal, run,
}: Props) {
  const [entryMode, setEntryMode] = useState<'catalog' | 'describe'>('catalog');
  const [prompt, setPrompt] = useState('');
  const [parsing, setParsing] = useState(false);
  const [parseError, setParseError] = useState('');
  const [proposal, setProposal] = useState<RequirementProposal | null>(null);
  const [selectedAltIndex, setSelectedAltIndex] = useState<number | null>(null);
  const parseAbort = useRef<AbortController | null>(null);

  const canDescribe = profiles.some((item) => item.id === 'custom');
  const sectors = [...new Set(profiles.map((item) => item.sector))];
  const subtypes = profile.subtypes ?? [];
  const { model, applicableQuestions } = effective;
  const total = Object.values(effective.weights).reduce((sum, weight) => sum + weight, 0);
  const manualCount = Object.keys(manualWeights).length + Object.keys(manualConstraints).length;
  const isCustomMode = profile.id === 'custom';
  const unmeasurables = profile.unmeasurable_indicators ?? [];
  const limitations = profile.methodological_limitations ?? [];

  async function analyzeDescription() {
    if (prompt.trim().length < 5) {
      setParseError('Describe la instalación con al menos 5 caracteres.');
      return;
    }
    parseAbort.current?.abort();
    const controller = new AbortController();
    parseAbort.current = controller;
    setParsing(true);
    setParseError('');
    try {
      const next = await api.parseRequirements(prompt.trim(), controller.signal);
      if (!controller.signal.aborted) {
        setProposal(next);
        setSelectedAltIndex(null);
      }
    } catch (reason) {
      if (!controller.signal.aborted) {
        setParseError(reason instanceof Error ? reason.message : 'No se pudo interpretar la descripción.');
      }
    } finally {
      if (!controller.signal.aborted) setParsing(false);
    }
  }

  const activeAlternative: AlternativePreset | null =
    proposal && selectedAltIndex !== null ? (proposal.alternatives?.[selectedAltIndex] ?? null) : null;

  const previewProfileId = activeAlternative ? activeAlternative.profile_id : proposal?.recommended_profile_id ?? '';
  const previewProfileName = activeAlternative ? activeAlternative.profile_name : proposal?.recommended_profile_name ?? '';
  const previewSubtypeId = activeAlternative ? (activeAlternative.subtype_id ?? null) : (proposal?.recommended_subtype_id ?? null);
  const previewSubtypeName = activeAlternative ? (activeAlternative.subtype_name ?? null) : (proposal?.recommended_subtype_name ?? null);
  const previewSector = activeAlternative ? activeAlternative.sector : proposal?.detected_sector ?? '';
  const previewSustainabilityEnabled = activeAlternative
    ? (activeAlternative.suggested_sustainability_enabled ?? true)
    : (proposal?.suggested_sustainability_enabled ?? true);
  const previewWeights = activeAlternative ? (activeAlternative.suggested_weights ?? {}) : (proposal?.suggested_weights ?? {});
  const previewConstraints = activeAlternative ? (activeAlternative.suggested_constraints ?? []) : (proposal?.suggested_constraints ?? []);
  const previewAnswers = activeAlternative ? (activeAlternative.suggested_answers ?? {}) : (proposal?.suggested_answers ?? {});

  const sortedPreviewWeights = Object.entries(previewWeights)
    .filter(([, value]) => value > 0)
    .sort(([, a], [, b]) => b - a);
  const previewTotalWeight = sortedPreviewWeights.reduce((sum, [, value]) => sum + value, 0);

  return (
    <form className="configuration" onSubmit={(event) => { event.preventDefault(); run(); }}>
      {canDescribe && <div className="mode-switcher" role="tablist" aria-label="Modo de entrada del configurador">
        <button
          type="button"
          role="tab"
          aria-selected={entryMode === 'catalog'}
          onClick={() => setEntryMode('catalog')}
        >
          <Layers size={14} /> Elegir del catálogo
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={entryMode === 'describe'}
          onClick={() => setEntryMode('describe')}
        >
          <Sparkles size={14} /> Describir proyecto
        </button>
      </div>}

      {canDescribe && entryMode === 'describe' ? (
        <div className="describe-panel" role="tabpanel" aria-label="Describir proyecto en lenguaje natural">
          <label className="advisor-field">
            <span>Describe actividad, escala, suministros, tiempos de acceso o exclusiones</span>
            <textarea
              rows={4}
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              placeholder="Ej. Centro de datos hyperscale de 0.08 GW en 15 ha sin consumo de agua ni aeropuerto cercano, a menos de 20 minutos de autovía..."
            />
          </label>
          <p className="muted describe-hint">
            Admite unidades (kW/MW/GW, m²/ha/km², l/s, m³/h), minutos de acceso y negaciones («sin agua», «sin aeropuerto»).
          </p>
          <div className="advisor-chips">
            {advisorExamples.map((example) => (
              <button key={example} type="button" className="chip-button" onClick={() => setPrompt(example)}>
                {example}
              </button>
            ))}
          </div>
          <button type="button" className="secondary-button advisor-submit" disabled={parsing} onClick={analyzeDescription}>
            <Sparkles size={14} /> {parsing ? 'Analizando requisitos…' : 'Analizar descripción del proyecto'}
          </button>
          {parseError && <p className="error-box" role="alert">{parseError}</p>}

          {proposal && (
            <div className="proposal-card">
              <div className="proposal-meta">
                <span className={`engine-badge ${proposal.engine}`}>
                  {proposal.engine === 'gemini_hybrid' ? 'Motor híbrido Gemini' : 'NLU determinista'}
                </span>
                <span className={`confidence-badge ${proposal.confidence}`}>
                  {confidenceLabels[proposal.confidence]}
                </span>
              </div>

              <div className="proposal-header">
                <span className="proposal-badge">{sectorNames[previewSector] ?? previewSector}</span>
                <span className={`proposal-sust-badge ${previewSustainabilityEnabled ? 'on' : 'off'}`}>
                  <Leaf size={11} /> {previewSustainabilityEnabled ? 'Sostenibilidad activa' : 'Sostenibilidad OFF'}
                </span>
                <strong>
                  {previewProfileName}
                  {previewSubtypeName ? ` · ${previewSubtypeName}` : ''}
                </strong>
              </div>
              <p className="proposal-summary">
                {activeAlternative ? activeAlternative.fit_reason : proposal.summary}
              </p>

              {(proposal.exclusions_applied?.length ?? 0) > 0 && (
                <div className="proposal-exclusions">
                  <strong><ShieldBan size={13} /> Exclusiones y negaciones respetadas</strong>
                  <ul>
                    {proposal.exclusions_applied?.map((item) => <li key={item}>{item}</li>)}
                  </ul>
                </div>
              )}

              {proposal.detected_needs.length > 0 && (
                <details open className="proposal-section">
                  <summary>Interpretación aplicada ({proposal.detected_needs.length})</summary>
                  <ul className="proposal-needs">
                    {proposal.detected_needs.map((need) => (
                      <li key={need}><CheckCircle2 size={12} /> <span>{need}</span></li>
                    ))}
                  </ul>
                </details>
              )}

              {sortedPreviewWeights.length > 0 && (
                <details open className="proposal-section">
                  <summary>Vista previa de prioridades</summary>
                  <ul className="proposal-weights">
                    {sortedPreviewWeights.map(([metricId, value]) => {
                      const share = previewTotalWeight > 0 ? Math.round((value / previewTotalWeight) * 100) : 0;
                      return (
                        <li key={metricId}>
                          <span className="weight-id">{metricId.replace(/_/g, ' ')}</span>
                          <span className="weight-track">
                            <span className="weight-bar" style={{ width: `${Math.min(100, share)}%` }} />
                          </span>
                          <span className="weight-val">{share} %</span>
                        </li>
                      );
                    })}
                  </ul>
                </details>
              )}

              {previewConstraints.length > 0 && (
                <details open className="proposal-section">
                  <summary>Restricciones propuestas ({previewConstraints.length})</summary>
                  <ul className="proposal-constraints">
                    {previewConstraints.map((c) => (
                      <li key={`${c.metric_id}-${c.operator}`}>
                        <span className="constraint-metric">{c.metric_id.replace(/_/g, ' ')}</span>
                        <span className="constraint-val">{c.operator === 'gte' ? '≥' : '≤'} {c.value} {c.unit}</span>
                      </li>
                    ))}
                  </ul>
                </details>
              )}

              {(proposal.unmeasurable_notices?.length ?? 0) > 0 && (
                <div className="proposal-unmeasurable" role="note">
                  <strong><TriangleAlert size={13} /> Factores no medibles regionalmente</strong>
                  <ul>
                    {proposal.unmeasurable_notices?.map((notice) => <li key={notice}>{notice}</li>)}
                  </ul>
                </div>
              )}

              {(proposal.alternatives?.length ?? 0) > 0 && (
                <div className="proposal-alternatives">
                  <strong>Alternativas cercanas</strong>
                  <div className="alt-buttons">
                    <button
                      type="button"
                      className={`alt-chip ${selectedAltIndex === null ? 'active' : ''}`}
                      onClick={() => setSelectedAltIndex(null)}
                    >
                      Principal: {proposal.recommended_profile_name}
                      {proposal.recommended_subtype_name ? ` · ${proposal.recommended_subtype_name}` : ''}
                    </button>
                    {proposal.alternatives?.map((alt, idx) => (
                      <button
                        key={`${alt.profile_id}-${alt.subtype_id ?? 'base'}`}
                        type="button"
                        className={`alt-chip ${selectedAltIndex === idx ? 'active' : ''}`}
                        onClick={() => setSelectedAltIndex(idx)}
                      >
                        {alt.profile_name}{alt.subtype_name ? ` · ${alt.subtype_name}` : ''}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <button
                type="button"
                className="primary-button proposal-apply"
                onClick={() => {
                  applyProposal({
                    profileId: previewProfileId,
                    subtypeId: previewSubtypeId,
                    sustainabilityEnabled: previewSustainabilityEnabled,
                    answers: previewAnswers,
                    weights: previewWeights,
                    constraints: previewConstraints,
                  });
                  setEntryMode('catalog');
                }}
              >
                Cargar en el configurador <ArrowRight size={15} />
              </button>
            </div>
          )}
        </div>
      ) : (
        <>
          <div className="field-group">
            <label>Sector<select value={profile.sector} onChange={(event) => {
              const choice = profiles.find((item) => item.sector === event.target.value);
              if (choice) pickProfile(choice);
            }}>
              {sectors.map((sector) => <option key={sector} value={sector}>{sectorNames[sector] ?? sector}</option>)}
            </select></label>

            <label>Instalación<select value={profile.id} onChange={(event) => {
              const choice = profiles.find((item) => item.id === event.target.value);
              if (choice) pickProfile(choice);
            }}>
              {profiles.filter((item) => item.sector === profile.sector).map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select></label>

            {subtypes.length > 0 && (
              <label>Subtipo de actividad<select
                value={subtypeId ?? ''}
                onChange={(event) => pickSubtype(event.target.value || null)}
              >
                {subtypes.map((sub) => (
                  <option key={sub.id} value={sub.id}>{sub.name}</option>
                ))}
              </select></label>
            )}

            <p className="muted profile-description">{model.subtype?.description ?? profile.description}</p>

            <label>Territorio<select value={territory?.id ?? ''} onChange={(event) => pickTerritory(event.target.value)}>
              {!territory && <option value="">Sin territorio disponible</option>}
              {territories.map((option) => <option key={option.id} value={option.id} disabled={!option.enabled}>
                {option.name} ({option.region_count}){option.enabled ? '' : live ? ' · cartografía incompleta' : ' · sin cobertura'}
              </option>)}
            </select></label>

            <label>Nivel NUTS<select value={level} onChange={(event) => pickLevel(Number(event.target.value) as NutsLevel)}>
              <option value={2}>NUTS 2 · Regiones</option>
              <option value={3}>NUTS 3 · Subregiones / provincias</option>
            </select></label>

            <div className="coverage-status" aria-live="polite">
              <i />{live ? 'El análisis usa los datos guardados de Locatan. Los indicadores sin una fuente integrada quedan pendientes.' : coverageLoading ? 'Consultando cobertura…' : coverage
                ? `${coverage.eligible_regions} de ${coverage.region_count} regiones evaluables · ${percent(coverage.mean_coverage)} de cobertura media`
                : 'Cobertura sin confirmar'}
            </div>
            {coverage?.warnings.length ? <ul className="muted inline-warnings">{coverage.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul> : null}
          </div>

          <div className={`sustainability-card ${sustainabilityEnabled ? 'enabled' : 'disabled'}`}>
            <div className="sustainability-head">
              <div className="sustainability-title">
                <Leaf size={15} />
                <strong>Sostenibilidad y renovables</strong>
                <span className={`sust-status-pill ${effective.sustainabilitySharePct > 0 ? 'on' : 'off'}`}>
                  {effective.sustainabilitySharePct > 0
                    ? `${format(effective.sustainabilitySharePct, 1)} % del peso`
                    : '0 % · OFF'}
                </span>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={sustainabilityEnabled}
                aria-label="Incluir criterios de sostenibilidad y energías renovables"
                className={`sust-switch ${sustainabilityEnabled ? 'on' : 'off'}`}
                onClick={() => toggleSustainability(!sustainabilityEnabled)}
              >
                <span className="sust-switch-knob" />
              </button>
            </div>
            <div className="sust-balance-bar" aria-hidden="true">
              <span className="sust-bar-op" style={{ width: `${Math.max(0, Math.min(100, effective.operationalSharePct))}%` }} />
              <span className="sust-bar-green" style={{ width: `${Math.max(0, Math.min(100, effective.sustainabilitySharePct))}%` }} />
            </div>
            <small className="sustainability-hint">
              {sustainabilityEnabled
                ? `Equilibrio ${format(effective.operationalSharePct, 1)} % operativa / ${format(effective.sustainabilitySharePct, 1)} % sostenibilidad (eólica, suelo responsable, intermodalidad y clima) sin opacar ubicaciones top.`
                : 'Desactivado: el 100 % de la puntuación evalúa exclusivamente factores operativos y de negocio.'}
            </small>
          </div>

          {applicableQuestions.length > 0 && (
            <section className="config-section guided-section" aria-label="Cuestionario sectorial">
              <div className="section-head">
                <h3><ClipboardList size={15} /> Cuestionario del proyecto</h3>
                <button type="button" className="text-button" onClick={resetAnswers}>
                  <RotateCcw size={12} /> Reiniciar
                </button>
              </div>
              <p className="muted">Responde los parámetros clave de tu implantación para adaptar requisitos mínimos y prioridades.</p>
              <div className="questionnaire-list">
                {applicableQuestions.map((question) => (
                  <QuestionField
                    key={question.id}
                    question={question}
                    value={answers[question.id] ?? ''}
                    onChange={(val) => updateAnswer(question.id, val)}
                  />
                ))}
              </div>
              {effective.activeEffects.length > 0 && (
                <div className="guided-effects" aria-live="polite">
                  <strong>Ajustes aplicados por tus respuestas:</strong>
                  <ul>
                    {effective.activeEffects.map((effect) => <li key={effect}>{effect}</li>)}
                  </ul>
                </div>
              )}
            </section>
          )}

          <div className="methodology-group" aria-label="Ficha metodológica del perfil">
            <details className="methodology-accordion">
              <summary><BookOpen size={14} /> Objetivo y necesidades operativas</summary>
              <div className="methodology-content">
                <p>{model.businessObjective}</p>
                {model.operationalNeeds.length > 0 && <>
                  <strong>Necesidades operativas clave</strong>
                  <ul>{model.operationalNeeds.map((item) => <li key={item}>{item}</li>)}</ul>
                </>}
                {model.essentialRequirements.length > 0 && <>
                  <strong>Requisitos imprescindibles</strong>
                  <ul>{model.essentialRequirements.map((item) => <li key={item}>{item}</li>)}</ul>
                </>}
                {model.keyPreferences.length > 0 && <>
                  <strong>Preferencias importantes</strong>
                  <ul>{model.keyPreferences.map((item) => <li key={item}>{item}</li>)}</ul>
                </>}
              </div>
            </details>

            <details className="methodology-accordion">
              <summary><SlidersHorizontal size={14} /> Justificación de pesos e hipótesis ({model.criteria.filter((c) => effective.weights[c.metric_id] > 0).length} activos)</summary>
              <div className="methodology-content">
                <ul className="rationale-list">
                  {model.criteria.map((item) => (
                    <li key={item.metric_id}>
                      <div className="rationale-head">
                        <strong>{item.label}</strong>
                        <span className="rationale-tags">
                          {item.pillar === 'sustainability' && (
                            <span className="pillar-badge sustainability"><Leaf size={10} /> Sostenible</span>
                          )}
                          <span className={`tier-badge ${item.tier ?? 'primary'}`}>
                            {item.tier === 'secondary' ? 'Secundario' : 'Relevante'}
                          </span>
                          {item.is_hypothesis && <span className="hypothesis-badge">Hipótesis inicial</span>}
                          <strong>{effective.weights[item.metric_id]} pt</strong>
                        </span>
                      </div>
                      {item.rationale && <p>{item.rationale}</p>}
                      {item.weight_justification && <small>{item.weight_justification}</small>}
                      <small className="bounds-note">
                        Normalización lineal ({item.direction === 'maximize' ? '↑ máx.' : '↓ mín.'}): tramo útil {item.utility_min}–{item.utility_max} {item.unit}
                      </small>
                    </li>
                  ))}
                </ul>
              </div>
            </details>

            {(unmeasurables.length > 0 || limitations.length > 0 || model.warnings.length > 0) && (
              <details className="methodology-accordion">
                <summary><TriangleAlert size={14} /> Datos no medibles y limitaciones ({unmeasurables.length})</summary>
                <div className="methodology-content">
                  {unmeasurables.length > 0 && <>
                    <strong>Indicadores no medibles con las fuentes regionales actuales</strong>
                    <ul className="unmeasurable-list">
                      {unmeasurables.map((item) => (
                        <li key={item.name}>
                          <strong>{item.name}</strong>
                          <span><em>Relevancia:</em> {item.why_relevant}</span>
                          <span><em>Por qué no se mide:</em> {item.why_unmeasurable}</span>
                          <span><em>Verificación recomendada:</em> {item.recommended_verification}</span>
                        </li>
                      ))}
                    </ul>
                  </>}
                  {limitations.length > 0 && <>
                    <strong>Limitaciones metodológicas</strong>
                    <ul>{limitations.map((item) => <li key={item}>{item}</li>)}</ul>
                  </>}
                  {model.warnings.length > 0 && <>
                    <strong>Advertencias operativas</strong>
                    <ul>{model.warnings.map((item) => <li key={item}>{item}</li>)}</ul>
                  </>}
                </div>
              </details>
            )}
          </div>

          <details className="config-section expert-accordion" key={profile.id} open={isCustomMode || undefined}>
            <summary className="expert-summary">
              <span>Ajuste experto de requisitos y pesos</span>
              {manualCount > 0 && <span className="origin-badge manual">{manualCount} manual{manualCount > 1 ? 'es' : ''}</span>}
            </summary>

            <div className="expert-body">
              {manualCount > 0 && (
                <div className="manual-banner">
                  <span>Los retoques manuales prevalecen sobre el cuestionario.</span>
                  <button type="button" className="text-button" onClick={resetAllManualOverrides}>
                    <RotateCcw size={12} /> Restablecer todo al cuestionario
                  </button>
                </div>
              )}

              {model.allowedConstraints.length > 0 && (
                <div className="expert-subsection">
                  <h3>Requisitos obligatorios</h3>
                  <p className="muted">Filtra regiones fijando límites mínimos o máximos. Déjalo vacío si no aplica.</p>
                  {model.allowedConstraints.map((item) => {
                    const isManual = Object.prototype.hasOwnProperty.call(manualConstraints, item.metric_id);
                    const isFromQ = item.metric_id in effective.questionnaireConstraints;
                    return (
                      <ConstraintField
                        key={item.metric_id}
                        item={item}
                        value={effective.constraintValues[item.metric_id] ?? ''}
                        isManual={isManual}
                        isFromQuestionnaire={isFromQ}
                        change={(val) => setManualConstraint(item.metric_id, val)}
                        resetManual={() => clearManualConstraint(item.metric_id)}
                      />
                    );
                  })}
                </div>
              )}

              <div className="expert-subsection">
                <div className="section-head">
                  <h3>Pesos de criterios</h3>
                  {Object.keys(manualWeights).length > 0 && (
                    <button
                      className="text-button"
                      type="button"
                      onClick={() => Object.keys(manualWeights).forEach((id) => clearManualWeight(id))}
                    >
                      <RotateCcw size={13} /> Restablecer pesos
                    </button>
                  )}
                </div>
                {model.criteria.map(({ metric_id, label, description, rationale, direction, weight, pillar }) => {
                  const currentWeight = effective.weights[metric_id] ?? 0;
                  const isManual = Object.prototype.hasOwnProperty.call(manualWeights, metric_id);
                  const maxSlider = Math.max(100, weight, currentWeight);
                  return (
                    <label className="slider" key={metric_id} title={description}>
                      <span className="field-title">
                        {label}
                        {pillar === 'sustainability' && (
                          <span className="pillar-badge sustainability"><Leaf size={10} /> Sostenible</span>
                        )}
                        {isManual && (
                          <span className="origin-badge manual">
                            Ajustado manualmente
                            <button
                              type="button"
                              className="badge-reset"
                              title="Restablecer al cuestionario"
                              aria-label={`Restablecer peso de ${label}`}
                              onClick={(event) => { event.preventDefault(); clearManualWeight(metric_id); }}
                            >
                              ↺
                            </button>
                          </span>
                        )}
                      </span>
                      <output>{currentWeight}</output>
                      <small className="field-hint">
                        <b className={`direction-tag ${direction}`}>{directionLabel[direction]}</b> · {rationale ?? description}
                      </small>
                      <input
                        type="range"
                        min="0"
                        max={maxSlider}
                        aria-label={label}
                        value={currentWeight}
                        onChange={(event) => setManualWeight(metric_id, Number(event.target.value))}
                      />
                    </label>
                  );
                })}
                <div className="total-row"><span>Total de pesos (se normalizan a 100 %)</span><strong>{total}</strong></div>
              </div>
            </div>
          </details>

          <button className="primary-button" type="submit" disabled={busy || coverageLoading || !canAnalyze || total === 0}>
            {busy ? 'Calculando…' : hasAnalysis ? 'Recalcular análisis' : 'Ejecutar análisis'} <ArrowRight size={17} />
          </button>
        </>
      )}
    </form>
  );
}

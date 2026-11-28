import { useRef, useState } from 'react';
import { ArrowRight, RotateCcw, ShieldCheck, Sparkles } from 'lucide-react';
import { api, type AnalysisRequest, type Coverage, type Profile, type RequirementProposal, type Territory } from '../lib/api/client';
import { percent } from '../lib/results';

type Allowed = Profile['allowed_constraints'][number];
type Draft = Record<string, string>;
const operatorLabel = { gte: 'mín.', lte: 'máx.' };

export function defaultWeights(profile: Profile) {
  return Object.fromEntries(profile.criteria.map(({ metric_id, weight }) => [metric_id, weight]));
}

export function configuredConstraints(profile: Profile, values: Draft) {
  return profile.allowed_constraints.flatMap((item) => {
    const value = values[item.metric_id]?.trim();
    return value ? [{ metric_id: item.metric_id, unit: item.unit, operator: item.operators[0], value: Number(value) }] : [];
  }) satisfies NonNullable<AnalysisRequest['constraints']>;
}

function ConstraintField({ item, value, change }: { item: Allowed; value: string; change: (value: string) => void }) {
  return (
    <label className="constraint-field">
      <span>{item.label}<small>{item.scope === 'site' ? 'Verificación local' : 'Indicador regional'}</small></span>
      <span className="threshold">
        <span>{operatorLabel[item.operators[0]]}</span>
        <input type="number" min={item.valid_min} max={item.valid_max} step="any" value={value}
          aria-label={item.label} onChange={(event) => change(event.target.value)} placeholder="—" />
        <span>{item.unit}</span>
      </span>
    </label>
  );
}

type Props = {
  profiles: Profile[];
  profile: Profile;
  territory?: Territory;
  territories: Territory[];
  weights: Record<string, number>;
  values: Draft;
  coverage?: Coverage;
  coverageLoading: boolean;
  busy: boolean;
  hasAnalysis: boolean;
  pickProfile: (profile: Profile) => void;
  pickTerritory: (id: string) => void;
  updateWeights: (weights: Record<string, number>) => void;
  updateValues: (values: Draft) => void;
  applyProposal: (proposal: RequirementProposal) => void;
  run: () => void;
};

const sectorNames: Record<string, string> = {
  industrial: 'Industrial',
  tourism: 'Turismo',
  energy: 'Energía',
  technology: 'Tecnología',
  custom: 'Modo libre',
};

const advisorExamples = [
  'Quiero construir una fábrica de baterías de litio de 50 MW con acceso a carretera, agua y autoconsumo solar',
  'Centro de datos para IA con fibra, baja latencia y subestación eléctrica cercana',
  'Planta de generación solar fotovoltaica de 30 MW conectada a subestación',
  'Hotel y resort de lujo con conexión a aeropuerto internacional y alta demanda turística',
  'Camping y glamping en entorno natural con autoconsumo solar y bajo estrés hídrico',
  'Centro de congresos con banda ancha de alta velocidad y aeropuerto próximo',
  'Hub logístico con acceso a autopista y gran superficie de terreno llano',
  'Centro de I+D biotecnológico cerca de universidad con talento cualificado',
];

export function Configurator({
  profiles, profile, territory, territories, weights, values, coverage, coverageLoading, busy, hasAnalysis,
  pickProfile, pickTerritory, updateWeights, updateValues, applyProposal, run,
}: Props) {
  const [advisorOpen, setAdvisorOpen] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [parsing, setParsing] = useState(false);
  const [parseError, setParseError] = useState('');
  const [proposal, setProposal] = useState<RequirementProposal | null>(null);
  const parseAbort = useRef<AbortController | null>(null);

  const sectors = [...new Set(profiles.map((item) => item.sector))];
  const effectiveWeights = { ...defaultWeights(profile), ...weights };
  const total = Object.values(effectiveWeights).reduce((sum, weight) => sum + weight, 0);
  const mandatoryPolicy = profile.mandatory_policy ?? [];

  async function analyzeRequirements() {
    if (prompt.trim().length < 5) {
      setParseError('Describe tu proyecto con al menos 5 caracteres.');
      return;
    }
    parseAbort.current?.abort();
    const controller = new AbortController();
    parseAbort.current = controller;
    setParsing(true);
    setParseError('');
    try {
      const result = await api.parseRequirements(prompt.trim(), controller.signal);
      if (!controller.signal.aborted) setProposal(result);
    } catch (reason) {
      if (!controller.signal.aborted) {
        setParseError(reason instanceof Error ? reason.message : 'No se pudo analizar la descripción.');
      }
    } finally {
      if (!controller.signal.aborted) setParsing(false);
    }
  }

  return (
    <form className="configuration" onSubmit={(event) => { event.preventDefault(); run(); }}>
      <div className="advisor-box">
        <button type="button" className="advisor-toggle" aria-expanded={advisorOpen} onClick={() => setAdvisorOpen((open) => !open)}>
          <Sparkles size={15} /><span>Asesor inteligente (Modo libre)</span>
        </button>
        {advisorOpen && (
          <div className="advisor-body">
            <label>Describe tu instalación y necesidades
              <textarea rows={3} value={prompt} onChange={(event) => setPrompt(event.target.value)}
                placeholder="Ej. Quiero construir una fábrica de baterías de 25 MW con acceso a carretera, agua y generación solar..." />
            </label>
            <div className="advisor-chips">
              {advisorExamples.map((example) => (
                <button key={example} type="button" className="chip-button" onClick={() => setPrompt(example)}>{example}</button>
              ))}
            </div>
            <button type="button" className="secondary-button" disabled={parsing} onClick={analyzeRequirements}>
              <Sparkles size={14} /> {parsing ? 'Interpretando…' : 'Proponer configuración'}
            </button>
            {parseError && <p className="error-box" role="alert">{parseError}</p>}
            {proposal && (
              <div className="proposal-card">
                <div className="proposal-header">
                  <span className="proposal-badge">{proposal.detected_sector}</span>
                  <strong>{proposal.recommended_profile_name}</strong>
                </div>
                <p className="proposal-summary">{proposal.summary}</p>

                {proposal.detected_needs.length > 0 && (
                  <details open className="proposal-section">
                    <summary>Necesidades detectadas ({proposal.detected_needs.length})</summary>
                    <ul className="proposal-needs">
                      {proposal.detected_needs.map((need) => <li key={need}>✓ {need}</li>)}
                    </ul>
                  </details>
                )}

                {Object.keys(proposal.suggested_weights).length > 0 && (
                  <details open className="proposal-section">
                    <summary>Pesos ajustados al proyecto</summary>
                    <ul className="proposal-weights">
                      {Object.entries(proposal.suggested_weights)
                        .sort(([, a], [, b]) => b - a)
                        .map(([metricId, w]) => (
                          <li key={metricId}>
                            <span className="weight-id">{metricId.replace(/_/g, ' ')}</span>
                            <span className="weight-bar" style={{ width: `${Math.min(100, w)}%` }} />
                            <span className="weight-val">{w}</span>
                          </li>
                        ))}
                    </ul>
                  </details>
                )}

                {proposal.suggested_constraints.length > 0 && (
                  <details open className="proposal-section">
                    <summary>Restricciones sugeridas ({proposal.suggested_constraints.length})</summary>
                    <ul className="proposal-constraints">
                      {proposal.suggested_constraints.map((c) => (
                        <li key={c.metric_id + c.operator}>
                          <span className="constraint-metric">{c.metric_id.replace(/_/g, ' ')}</span>
                          <span className="constraint-op">{c.operator === 'gte' ? '≥' : '≤'}</span>
                          <span className="constraint-val">{c.value} {c.unit}</span>
                        </li>
                      ))}
                    </ul>
                  </details>
                )}

                <button type="button" className="primary-button proposal-apply" onClick={() => { applyProposal(proposal); setAdvisorOpen(false); }}>
                  Aplicar propuesta al configurador <ArrowRight size={15} />
                </button>
              </div>
            )}
          </div>
        )}
      </div>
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
          {profiles.filter((item) => item.sector === profile.sector).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <p className="muted profile-description">{profile.description}</p>
        <label>Territorio<select value={territory?.id ?? ''} onChange={(event) => pickTerritory(event.target.value)}>
          {!territory && <option value="">Sin territorio disponible</option>}
          {territories.map((option) => <option key={option.id} value={option.id} disabled={!option.enabled}>
            {option.name}{option.enabled ? '' : ' · sin cobertura'}
          </option>)}
        </select></label>
        <div className="coverage-status" aria-live="polite">
          <i />{coverageLoading ? 'Consultando cobertura…' : coverage
            ? `${coverage.eligible_regions} de ${coverage.region_count} regiones evaluables · ${percent(coverage.mean_coverage)} de cobertura media`
            : 'Cobertura sin confirmar'}
        </div>
        {coverage?.warnings.length ? <ul className="muted inline-warnings">{coverage.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul> : null}
      </div>

      {mandatoryPolicy.length > 0 && <section className="config-section policy-box" aria-label="Política ambiental y renovable obligatoria">
        <div className="section-head"><h3><ShieldCheck size={15} /> Política ambiental obligatoria</h3><span className="policy-lock">Activa</span></div>
        <p className="muted">Criterios transversales no desactivables. Las regiones que los incumplan quedan excluidas.</p>
        <ul className="policy-list">
          {mandatoryPolicy.map((rule) => (
            <li key={rule.id}>
              <strong>{rule.label}</strong>
              <span>{rule.operator === 'gte' ? 'mín.' : 'máx.'} {rule.value} {rule.unit}</span>
            </li>
          ))}
        </ul>
      </section>}

      {profile.allowed_constraints.length > 0 && <section className="config-section">
        <h3>Requisitos obligatorios</h3>
        <p className="muted">Deja vacío un umbral si no aplica.</p>
        {profile.allowed_constraints.map((item) => <ConstraintField key={item.metric_id} item={item}
          value={values[item.metric_id] ?? ''} change={(value) => updateValues({ ...values, [item.metric_id]: value })} />)}
      </section>}

      <section className="config-section">
        <div className="section-head"><h3>Pesos de criterios</h3>
          <button className="text-button" type="button" onClick={() => updateWeights(defaultWeights(profile))}><RotateCcw size={13} /> Restablecer</button>
        </div>
        {profile.criteria.map(({ metric_id, label, description, weight }) => (
          <label className="slider" key={metric_id} title={description}>
            <span>{label}</span><output>{effectiveWeights[metric_id]}</output>
            <input type="range" min="0" max={Math.max(100, weight)}
              aria-label={label} value={effectiveWeights[metric_id]}
              onChange={(event) => updateWeights({ ...effectiveWeights, [metric_id]: Number(event.target.value) })} />
          </label>
        ))}
        <div className="total-row"><span>Total de pesos</span><strong>{total}</strong></div>
      </section>

      {profile.warnings?.length ? <details className="profile-warnings"><summary>Alcance del perfil</summary>
        <ul>{profile.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul>
      </details> : null}

      <button className="primary-button" type="submit" disabled={busy || coverageLoading || !coverage?.enabled || total === 0}>
        {busy ? 'Calculando…' : hasAnalysis ? 'Recalcular análisis' : 'Ejecutar análisis'} <ArrowRight size={17} />
      </button>
    </form>
  );
}

import { ArrowRight, RotateCcw } from 'lucide-react';
import type { AnalysisRequest, Coverage, NutsLevel, Profile, Territory } from '../lib/api/client';
import { percent } from '../lib/results';

type Allowed = Profile['allowed_constraints'][number];
type Draft = Record<string, string>;
const operatorLabel = { gte: 'mín. ≥', lte: 'máx. ≤' };
const directionLabel = { maximize: '↑ Más es mejor', minimize: '↓ Menos es mejor' };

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
  const scopeText = item.scope === 'site'
    ? 'Verificación local en parcela'
    : `Indicador regional (${item.valid_min}–${item.valid_max} ${item.unit})`;
  return (
    <label className="constraint-field">
      <span className="field-title">{item.label}</span>
      <span className="threshold">
        <span>{operatorLabel[item.operators[0]]}</span>
        <input type="number" min={item.valid_min} max={item.valid_max} step="any" value={value}
          aria-label={item.label} onChange={(event) => change(event.target.value)} placeholder="—" />
        <span>{item.unit}</span>
      </span>
      <small className="field-hint">{item.description} · {scopeText}</small>
    </label>
  );
}

type Props = {
  profiles: Profile[];
  profile: Profile;
  territory?: Territory;
  territories: Territory[];
  level: NutsLevel;
  weights: Record<string, number>;
  values: Draft;
  coverage?: Coverage;
  coverageLoading: boolean;
  canAnalyze: boolean;
  live: boolean;
  busy: boolean;
  hasAnalysis: boolean;
  pickProfile: (profile: Profile) => void;
  pickTerritory: (id: string) => void;
  pickLevel: (level: NutsLevel) => void;
  updateWeights: (weights: Record<string, number>) => void;
  updateValues: (values: Draft) => void;
  run: () => void;
};

const sectorNames: Record<string, string> = { industrial: 'Industrial', tourism: 'Turismo' };

export function Configurator({
  profiles, profile, territory, territories, level, weights, values, coverage, coverageLoading, canAnalyze, live, busy, hasAnalysis,
  pickProfile, pickTerritory, pickLevel, updateWeights, updateValues, run,
}: Props) {
  const sectors = [...new Set(profiles.map((item) => item.sector))];
  const effectiveWeights = { ...defaultWeights(profile), ...weights };
  const total = Object.values(effectiveWeights).reduce((sum, weight) => sum + weight, 0);

  return (
    <form className="configuration" onSubmit={(event) => { event.preventDefault(); run(); }}>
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
            {option.name} ({option.region_count}){option.enabled ? '' : live ? ' · cartografía incompleta' : ' · sin cobertura'}
          </option>)}
        </select></label>
        <label>Nivel NUTS<select value={level} onChange={(event) => pickLevel(Number(event.target.value) as NutsLevel)}>
          <option value={2}>NUTS 2 · Regiones</option>
          <option value={3}>NUTS 3 · Subregiones / provincias</option>
        </select></label>
        <div className="coverage-status" aria-live="polite">
          <i />{live ? 'El análisis usa los datos guardados de Locatan y encola los puntos que falten.' : coverageLoading ? 'Consultando cobertura…' : coverage
            ? `${coverage.eligible_regions} de ${coverage.region_count} regiones evaluables · ${percent(coverage.mean_coverage)} de cobertura media`
            : 'Cobertura sin confirmar'}
        </div>
        {coverage?.warnings.length ? <ul className="muted inline-warnings">{coverage.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul> : null}
      </div>

      {profile.allowed_constraints.length > 0 && <section className="config-section">
        <h3>Requisitos obligatorios</h3>
        <p className="muted">Filtra regiones fijando límites mínimos o máximos. Déjalo vacío si no aplica.</p>
        {profile.allowed_constraints.map((item) => <ConstraintField key={item.metric_id} item={item}
          value={values[item.metric_id] ?? ''} change={(value) => updateValues({ ...values, [item.metric_id]: value })} />)}
      </section>}

      <section className="config-section">
        <div className="section-head"><h3>Pesos de criterios</h3>
          <button className="text-button" type="button" onClick={() => updateWeights(defaultWeights(profile))}><RotateCcw size={13} /> Restablecer</button>
        </div>
        {profile.criteria.map(({ metric_id, label, description, direction, weight }) => (
          <label className="slider" key={metric_id} title={description}>
            <span className="field-title">{label}</span><output>{effectiveWeights[metric_id]}</output>
            <small className="field-hint"><b className={`direction-tag ${direction}`}>{directionLabel[direction]}</b> · {description}</small>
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

      <button className="primary-button" type="submit" disabled={busy || coverageLoading || !canAnalyze || total === 0}>
        {busy ? 'Calculando…' : hasAnalysis ? 'Recalcular análisis' : 'Ejecutar análisis'} <ArrowRight size={17} />
      </button>
    </form>
  );
}

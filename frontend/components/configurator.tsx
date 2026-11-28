import { ArrowRight, RotateCcw } from 'lucide-react';
import type { AnalysisRequest, Coverage, Profile, Territory } from '../lib/api/client';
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
  canAnalyze: boolean;
  live: boolean;
  busy: boolean;
  hasAnalysis: boolean;
  pickProfile: (profile: Profile) => void;
  pickTerritory: (id: string) => void;
  updateWeights: (weights: Record<string, number>) => void;
  updateValues: (values: Draft) => void;
  run: () => void;
};

const sectorNames: Record<string, string> = { industrial: 'Industrial', tourism: 'Turismo' };

export function Configurator({
  profiles, profile, territory, territories, weights, values, coverage, coverageLoading, canAnalyze, live, busy, hasAnalysis,
  pickProfile, pickTerritory, updateWeights, updateValues, run,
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
          {territories.map((option) => <option key={option.id} value={option.id} disabled={!option.enabled && option.id !== 'ES'}>
            {option.name}{option.enabled ? '' : ' · sin cobertura'}
          </option>)}
        </select></label>
        <div className="coverage-status" aria-live="polite">
          <i />{live ? 'La cobertura se comprobará con Locatan al ejecutar el análisis.' : coverageLoading ? 'Consultando cobertura…' : coverage
            ? `${coverage.eligible_regions} de ${coverage.region_count} regiones evaluables · ${percent(coverage.mean_coverage)} de cobertura media con los pesos del perfil`
            : 'Cobertura sin confirmar'}
        </div>
        {coverage?.warnings.length ? <ul className="muted inline-warnings">{coverage.warnings.map((warning) => <li key={warning}>{warning}</li>)}</ul> : null}
      </div>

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

      <button className="primary-button" type="submit" disabled={busy || coverageLoading || !canAnalyze || total === 0}>
        {busy ? (live ? 'Consultando Locatan…' : 'Calculando…') : hasAnalysis ? 'Recalcular análisis' : 'Ejecutar análisis'} <ArrowRight size={17} />
      </button>
    </form>
  );
}

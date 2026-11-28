'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, Compass, Database, FlaskConical, Layers3, MapPinned, SlidersHorizontal, TriangleAlert } from 'lucide-react';
import { api, type Analysis, type Coverage, type Detail, type Geography, type Profile, type RequirementProposal, type Snapshot, type Territory } from '../lib/api/client';
import { percent, toggleRegion } from '../lib/results';
import { Configurator, configuredConstraints, defaultWeights } from './configurator';
import { RegionMap } from './region-map';
import { Comparator, Ranking, RegionPanel } from './result-panels';

type Catalog = { profiles: Profile[]; territories: Territory[]; geography: Geography; snapshot: Snapshot };
type Selection = 'configuration' | 'ranking';
const emptyResults: Analysis['results'] = [];
const message = (error: unknown) => error instanceof Error ? error.message : 'Ocurrió un error inesperado.';

export function Dashboard() {
  const [catalog, setCatalog] = useState<Catalog>();
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [profileId, setProfileId] = useState('');
  const [territoryId, setTerritoryId] = useState('');
  const [weights, setWeights] = useState<Record<string, number>>({});
  const [constraints, setConstraints] = useState<Record<string, string>>({});
  const [coverageState, setCoverageState] = useState<{ key: string; value?: Coverage; error?: string }>();
  const [analysis, setAnalysis] = useState<Analysis>();
  const [analyzedTerritoryId, setAnalyzedTerritoryId] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const [compared, setCompared] = useState<string[]>([]);
  const [comparisonOpen, setComparisonOpen] = useState(false);
  const [details, setDetails] = useState<Record<string, Detail>>({});
  const [detailError, setDetailError] = useState('');
  const [tab, setTab] = useState<Selection>('configuration');
  const [mobilePanel, setMobilePanel] = useState<'side' | 'map' | 'detail'>('side');
  const request = useRef<AbortController | null>(null);
  const comparisonDialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([api.profiles(signal), api.territories(signal), api.geography(signal), api.snapshot(signal)])
      .then(([profiles, territories, geography, snapshot]) => {
        if (signal.aborted) return;
        setCatalog({ profiles, territories, geography, snapshot });
        setProfileId(profiles.find((item) => item.id === 'data_center')?.id ?? profiles[0]?.id ?? '');
        setTerritoryId(territories.find((item) => item.id === 'ES' && item.enabled)?.id
          ?? territories.find((item) => item.enabled)?.id ?? '');
      })
      .catch((reason: unknown) => { if (!signal.aborted) setLoadError(message(reason)); });
    return () => { controller.abort(); request.current?.abort(); };
  }, [attempt]);

  const profile = catalog?.profiles.find((item) => item.id === profileId);
  const territory = catalog?.territories.find((item) => item.id === territoryId);
  const coverageKey = profile && territory ? `${profile.id}/${territory.id}` : '';
  const coverage = coverageState?.key === coverageKey ? coverageState.value : undefined;
  const coverageError = coverageState?.key === coverageKey ? coverageState.error : undefined;
  useEffect(() => {
    if (!profile || !territory || !coverageKey) return;
    const controller = new AbortController();
    const { signal } = controller;
    api.coverage(profile.id, territory.countries, signal)
      .then((value) => { if (!signal.aborted) setCoverageState({ key: coverageKey, value }); })
      .catch((reason: unknown) => { if (!signal.aborted) setCoverageState({ key: coverageKey, error: message(reason) }); });
    return () => controller.abort();
  }, [coverageKey, profile, territory]);

  const results = analysis?.results ?? emptyResults;
  const displayedTerritory = analysis ? catalog?.territories.find((item) => item.id === analyzedTerritoryId) : territory;
  const geometry = catalog?.geography;
  const geography = useMemo(() => geometry && displayedTerritory ? {
    ...geometry,
    features: geometry.features.filter((feature) => displayedTerritory.countries.includes(feature.properties.country_code)),
  } : geometry, [geometry, displayedTerritory]);

  const selectedResult = results.find((item) => item.region_id === selected);
  const missingDetailKey = [...new Set([...(selected ? [selected] : []), ...(comparisonOpen ? compared : [])])]
    .filter((id) => !details[id]).join(',');
  const analysisId = analysis?.analysis_id;

  useEffect(() => {
    if (!analysisId || !missingDetailKey) return;
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all(missingDetailKey.split(',').map((id) => api.detail(analysisId, id, signal)))
      .then((responses) => {
        if (!signal.aborted) setDetails((previous) => ({
          ...previous,
          ...Object.fromEntries(responses.map((item) => [item.region_id, item])),
        }));
      })
      .catch((reason: unknown) => { if (!signal.aborted) setDetailError(message(reason)); });
    return () => controller.abort();
  }, [analysisId, missingDetailKey]);

  function cancelAnalysis() {
    request.current?.abort();
    setBusy(false);
    setError('');
  }

  function selectRegion(id: string) {
    if (results.some((item) => item.region_id === id)) {
      setDetailError('');
      setSelected(id);
      setMobilePanel('detail');
    }
  }

  async function runAnalysis() {
    if (!profile || !territory || !coverage?.enabled) return;
    cancelAnalysis();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    const payload = {
      profile_id: profile.id,
      territory: { countries: territory.countries, level: 2 },
      weights: { ...defaultWeights(profile), ...weights },
      constraints: configuredConstraints(profile, constraints),
      min_data_coverage: coverage.min_data_coverage,
      snapshot_id: catalog?.snapshot.snapshot_id,
    };

    try {
      const next = await api.analyze(payload, controller.signal);
      if (controller.signal.aborted) return;
      setAnalyzedTerritoryId(territory.id);
      setAnalysis(next);
      setDetails({});
      setDetailError('');
      setSelected((id) => next.results.some((item) => item.region_id === id) ? id : null);
      setCompared((list) => list.filter((id) => next.results.some((item) => item.region_id === id)));
      setTab('ranking');
    } catch (reason) {
      if (!controller.signal.aborted) setError(message(reason));
    } finally {
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  useEffect(() => {
    const dialog = comparisonDialog.current;
    if (!dialog || !comparisonOpen) return;
    dialog.showModal();
    return () => dialog.close();
  }, [comparisonOpen]);

  const coverageLoading = Boolean(coverageKey && !coverage && !coverageError);
  const mode = analysis?.data_mode ?? catalog?.snapshot.data_mode;
  const sufficient = results.filter((item) => item.score !== null).length;
  const activeProfile = catalog?.profiles.find((item) => item.id === analysis?.profile_id);
  const openComparison = () => { setDetailError(''); setComparisonOpen(true); };
  const closeDetail = () => { setSelected(null); setMobilePanel('map'); };
  const compareRegion = (id: string) => { setDetailError(''); setCompared((list) => toggleRegion(list, id)); };

  return <div className="application">
    <header className="topbar">
      <div className="brand"><div className="brand-mark"><Compass size={25} /></div><div><strong>SiteOptima</strong><small>Inteligencia territorial</small></div></div>
      <div className="snapshot-label" title={catalog?.snapshot.snapshot_id}><Database size={14} />
        {catalog ? `NUTS ${catalog.snapshot.geography_version.replace(/^NUTS[\s-]*/i, '')} · Nivel 2` : 'Catálogo territorial'}
      </div>
    </header>
    {mode === 'fixture' && <div className="demo-banner"><FlaskConical size={16} /><strong>Modo demostración</strong><span>Los indicadores son simulados.</span></div>}
    {loadError && <div className="page-alert error-box" role="alert"><TriangleAlert size={17} /> {loadError}
      <button className="text-button" onClick={() => { setLoadError(''); setAttempt((value) => value + 1); }}>Reintentar</button></div>}

    <nav className="mobile-nav" aria-label="Vista móvil">
      <button aria-pressed={mobilePanel === 'side'} onClick={() => setMobilePanel('side')}>Configuración y ranking</button>
      <button aria-pressed={mobilePanel === 'map'} onClick={() => setMobilePanel('map')}>Mapa</button>
      <button aria-pressed={mobilePanel === 'detail'} disabled={!selectedResult} onClick={() => setMobilePanel('detail')}>Detalle</button>
    </nav>

    <main className="workspace" data-mobile-panel={mobilePanel}>
      <aside className="sidebar">
        <div className="side-intro"><h1>Análisis territorial</h1><p>Evalúa dónde ubicar tu próxima instalación.</p></div>
        <div className="sidebar-tabs" aria-label="Panel de análisis">
          <button aria-pressed={tab === 'configuration'} onClick={() => setTab('configuration')}><SlidersHorizontal size={16} /> Configuración</button>
          <button aria-pressed={tab === 'ranking'} onClick={() => setTab('ranking')}><Layers3 size={16} /> Ranking {analysis && <span>{results.length}</span>}</button>
        </div>
        <div className="sidebar-content">
          {tab === 'configuration' ? profile && catalog ? <Configurator profiles={catalog.profiles} profile={profile} territory={territory}
            territories={catalog.territories} weights={weights} values={constraints} coverage={coverage} coverageLoading={coverageLoading}
            busy={busy} hasAnalysis={Boolean(analysis)}
            pickProfile={(item) => { cancelAnalysis(); setProfileId(item.id); setWeights({}); setConstraints({}); }}
            pickTerritory={(id) => { cancelAnalysis(); setTerritoryId(id); }}
            updateWeights={(next) => { cancelAnalysis(); setWeights(next); }}
            updateValues={(next) => { cancelAnalysis(); setConstraints(next); }}
            applyProposal={(proposal: RequirementProposal) => {
              cancelAnalysis();
              setProfileId(proposal.recommended_profile_id);
              setWeights(proposal.suggested_weights);
              setConstraints(
                Object.fromEntries(
                  proposal.suggested_constraints.map((item) => [item.metric_id, String(item.value)]),
                ),
              );
            }}
            run={runAnalysis} /> : <p className="muted" role="status">{loadError ? 'Catálogo no disponible.' : 'Cargando perfiles y territorios…'}</p>
            : <Ranking results={results} selected={selected} compared={compared} onSelect={selectRegion} onCompare={compareRegion} />}
          {coverageError && tab === 'configuration' && <p className="error-box" role="alert">{coverageError}</p>}
          {error && <p className="error-box" role="alert">{error}</p>}
          {tab === 'ranking' && !!compared.length && <button className="primary-button compare-open" onClick={openComparison}>
            <BarChart3 size={17} /> Comparar regiones ({compared.length}/3)</button>}
        </div>
      </aside>
      <section className="map-section" aria-label="Resultados en el mapa">
        <div className="map-heading">
          <div><span className="map-kicker"><MapPinned size={15} /> MAPA TERRITORIAL</span>
            <h2>{displayedTerritory?.name ?? 'Unión Europea'}</h2>
            <p>{analysis ? `${activeProfile?.name ?? analysis.profile_id} · ${sufficient} de ${results.length} regiones con puntuación`
              : 'Configura el análisis para ver la idoneidad regional.'}</p></div>
          {analysis && <div className="map-stat"><strong>{percent(results.length ? sufficient / results.length : 0)}</strong><small>regiones puntuadas</small></div>}
        </div>
        <RegionMap geography={geography} results={results} selected={selected} onSelect={selectRegion} />
        <footer className="map-footer">
          <span>Evaluación preliminar para orientar el estudio de ubicaciones.</span>
          {analysis && <span title={`Perfil v${analysis.profile_version} · Algoritmo v${analysis.algorithm_version}`}>{analysis.snapshot_id}</span>}
        </footer>
      </section>
      {selectedResult && <RegionPanel selected={selectedResult} detail={details[selectedResult.region_id]}
        busy={!details[selectedResult.region_id] && !detailError} error={detailError || undefined}
        compared={compared} close={closeDetail} compare={compareRegion} />}
    </main>

    <dialog className="comparison-overlay" ref={comparisonDialog} aria-label="Comparación regional"
      onCancel={(event) => { event.preventDefault(); setComparisonOpen(false); }}>
      {comparisonOpen && <Comparator details={compared.flatMap((id) => details[id] ? [details[id]] : [])}
        busy={Boolean(compared.length >= 2 && missingDetailKey && !detailError)} close={() => setComparisonOpen(false)} error={detailError || undefined} />}
    </dialog>
  </div>;
}

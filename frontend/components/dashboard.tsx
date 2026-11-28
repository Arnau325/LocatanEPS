'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, Compass, Database, FlaskConical, Layers3, MapPinned, SlidersHorizontal, TriangleAlert } from 'lucide-react';
import { api, type Analysis, type Coverage, type Detail, type Geography, type NutsLevel, type Profile, type Snapshot, type Territory } from '../lib/api/client';
import { defaultAnswers, resolveEffectiveConfiguration, type AnswerDraft, type ConstraintDraft } from '../lib/presets';
import { percent, toggleRegion } from '../lib/results';
import { Configurator, type ProposalSelection } from './configurator';
import { RegionMap } from './region-map';
import { Comparator, Ranking, RegionPanel } from './result-panels';

type BaseCatalog = { profiles: Profile[]; snapshot: Snapshot };
type LevelCatalog = { territories: Territory[]; geography: Geography };
type Selection = 'configuration' | 'ranking';
const emptyResults: Analysis['results'] = [];
const message = (error: unknown) => error instanceof Error ? error.message : 'Ocurrió un error inesperado.';

export function Dashboard() {
  const [catalog, setCatalog] = useState<BaseCatalog>();
  const [levels, setLevels] = useState<Partial<Record<NutsLevel, LevelCatalog>>>({});
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [profileId, setProfileId] = useState('');
  const [subtypeId, setSubtypeId] = useState<string | null>(null);
  const [answers, setAnswers] = useState<AnswerDraft>({});
  const [manualWeights, setManualWeights] = useState<Record<string, number>>({});
  const [manualConstraints, setManualConstraints] = useState<ConstraintDraft>({});
  const [territoryId, setTerritoryId] = useState('');
  const [level, setLevel] = useState<NutsLevel>(2);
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
    Promise.all([
      api.profiles(signal),
      api.territories(2, signal),
      api.geography(2, signal),
      api.territories(3, signal),
      api.geography(3, signal),
      api.snapshot(signal),
    ])
      .then(([profiles, territories2, geography2, territories3, geography3, snapshot]) => {
        if (signal.aborted) return;
        setCatalog({ profiles, snapshot });
        setLevels({
          2: { territories: territories2, geography: geography2 },
          3: { territories: territories3, geography: geography3 },
        });
        const initialProfile = profiles.find((item) => item.id === 'data_center') ?? profiles[0];
        if (initialProfile) {
          const initialSubtype = initialProfile.default_subtype_id ?? initialProfile.subtypes?.[0]?.id ?? null;
          setProfileId(initialProfile.id);
          setSubtypeId(initialSubtype);
          setAnswers(defaultAnswers(initialProfile, initialSubtype));
        }
        setTerritoryId(territories2.find((item) => item.id === 'EU27_NO' && item.enabled)?.id
          ?? territories2.find((item) => item.enabled)?.id ?? '');
      })
      .catch((reason: unknown) => { if (!signal.aborted) setLoadError(message(reason)); });
    return () => { controller.abort(); request.current?.abort(); };
  }, [attempt]);

  const currentLevelData = levels[level];
  useEffect(() => {
    if (!catalog || currentLevelData) return;
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([api.territories(level, signal), api.geography(level, signal)])
      .then(([territories, geography]) => {
        if (signal.aborted) return;
        setLevels((previous) => ({ ...previous, [level]: { territories, geography } }));
        setTerritoryId((current) => territories.some((item) => item.id === current && item.enabled)
          ? current
          : territories.find((item) => item.id === 'EU27_NO' && item.enabled)?.id
            ?? territories.find((item) => item.enabled)?.id ?? '');
      })
      .catch((reason: unknown) => { if (!signal.aborted) setLoadError(message(reason)); });
    return () => controller.abort();
  }, [catalog, currentLevelData, level]);

  const territories = currentLevelData?.territories ?? [];
  const profile = catalog?.profiles.find((item) => item.id === profileId);
  const territory = territories.find((item) => item.id === territoryId);

  const effective = useMemo(
    () => profile
      ? resolveEffectiveConfiguration(profile, subtypeId, answers, manualWeights, manualConstraints)
      : undefined,
    [profile, subtypeId, answers, manualWeights, manualConstraints],
  );

  const coverageKey = profile && territory ? `${profile.id}/${subtypeId ?? 'base'}/${territory.id}/${level}` : '';
  const coverage = coverageState?.key === coverageKey ? coverageState.value : undefined;
  const coverageError = coverageState?.key === coverageKey ? coverageState.error : undefined;
  useEffect(() => {
    if (!profile || !territory || !coverageKey) return;
    const controller = new AbortController();
    const { signal } = controller;
    api.coverage(profile.id, territory.countries, level, subtypeId, signal)
      .then((value) => { if (!signal.aborted) setCoverageState({ key: coverageKey, value }); })
      .catch((reason: unknown) => { if (!signal.aborted) setCoverageState({ key: coverageKey, error: message(reason) }); });
    return () => controller.abort();
  }, [coverageKey, level, profile, subtypeId, territory]);

  const analyzedLevel = (analysis?.level as NutsLevel | undefined) ?? 2;
  const scopeChanged = Boolean(analysis && (territoryId !== analyzedTerritoryId || level !== analyzedLevel));
  const showPreview = tab === 'configuration' && scopeChanged;
  const results = analysis && !showPreview ? analysis.results : emptyResults;
  const displayedLevel = analysis && !showPreview ? analyzedLevel : level;
  const displayedTerritories = levels[displayedLevel]?.territories ?? territories;
  const displayedTerritory = analysis && !showPreview
    ? displayedTerritories.find((item) => item.id === analyzedTerritoryId)
    : territory;
  const geometry = levels[displayedLevel]?.geography;
  const geography = useMemo(() => geometry && displayedTerritory ? {
    ...geometry,
    features: geometry.features.filter((feature) => displayedTerritory.countries.includes(feature.properties.country_code)),
  } : geometry, [geometry, displayedTerritory]);

  const selectedResult = results.find((item) => item.region_id === selected);
  const selectedSubregions = useMemo(
    () => displayedLevel === 2 && selected && levels[3]?.geography
      ? levels[3].geography.features
        .filter((feature) => feature.properties.region_id.startsWith(selected))
        .map((feature) => ({ id: feature.properties.region_id, name: feature.properties.name }))
      : [],
    [displayedLevel, levels, selected],
  );
  const missingDetailKey = [...new Set([...(selectedResult ? [selectedResult.region_id] : []), ...(comparisonOpen ? compared : [])])]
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

  function selectProfile(nextProfile: Profile) {
    cancelAnalysis();
    const nextSubtype = nextProfile.default_subtype_id ?? nextProfile.subtypes?.[0]?.id ?? null;
    setProfileId(nextProfile.id);
    setSubtypeId(nextSubtype);
    setAnswers(defaultAnswers(nextProfile, nextSubtype));
    setManualWeights({});
    setManualConstraints({});
  }

  function selectSubtype(nextSubtypeId: string | null) {
    if (!profile) return;
    cancelAnalysis();
    setSubtypeId(nextSubtypeId);
    const defaults = defaultAnswers(profile, nextSubtypeId);
    setAnswers((prev) => {
      const merged: AnswerDraft = { ...defaults };
      for (const key of Object.keys(defaults)) {
        if (prev[key] !== undefined && prev[key] !== '') {
          merged[key] = prev[key];
        }
      }
      return merged;
    });
    setManualWeights({});
    setManualConstraints({});
  }

  function applyProposal(selection: ProposalSelection) {
    if (!catalog) return;
    const targetProfile = catalog.profiles.find((item) => item.id === selection.profileId);
    if (!targetProfile) return;
    cancelAnalysis();
    const targetSubtype = selection.subtypeId ?? targetProfile.default_subtype_id ?? null;
    const baseAns = defaultAnswers(targetProfile, targetSubtype);
    for (const [k, v] of Object.entries(selection.answers ?? {})) {
      baseAns[k] = String(v);
    }
    const baseline = resolveEffectiveConfiguration(targetProfile, targetSubtype, baseAns, {}, {});

    const nextManualWeights: Record<string, number> = {};
    for (const [mId, wVal] of Object.entries(selection.weights)) {
      if (baseline.questionnaireWeights[mId] !== undefined && Math.abs(baseline.questionnaireWeights[mId] - wVal) > 0.05) {
        nextManualWeights[mId] = wVal;
      }
    }

    const nextManualConstraints: ConstraintDraft = {};
    const suggestedByMetric = new Map(selection.constraints.map((c) => [c.metric_id, c]));
    for (const [mId, c] of suggestedByMetric.entries()) {
      const qDerived = baseline.questionnaireConstraints[mId];
      if (!qDerived || Math.abs(qDerived.value - c.value) > 0.001) {
        nextManualConstraints[mId] = String(c.value);
      }
    }
    for (const mId of Object.keys(baseline.questionnaireConstraints)) {
      if (!suggestedByMetric.has(mId)) {
        nextManualConstraints[mId] = '';
      }
    }

    setProfileId(targetProfile.id);
    setSubtypeId(targetSubtype);
    setAnswers(baseAns);
    setManualWeights(nextManualWeights);
    setManualConstraints(nextManualConstraints);
  }

  function selectRegion(id: string | null) {
    setDetailError('');
    setSelected(id);
    if (id && results.some((item) => item.region_id === id)) {
      setMobilePanel('detail');
    }
  }

  function changeLevel(nextLevel: NutsLevel) {
    if (nextLevel === level && (!analysis || !scopeChanged)) return;
    cancelAnalysis();
    setSelected(null);
    setLevel(nextLevel);
    if (analysis && nextLevel !== analyzedLevel) {
      setTab('configuration');
    }
  }

  async function runAnalysis() {
    if (!profile || !effective || !territory || !coverage?.enabled) return;
    cancelAnalysis();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    const payload = {
      profile_id: profile.id,
      subtype_id: subtypeId,
      answers: Object.keys(effective.answersPayload).length > 0 ? effective.answersPayload : null,
      territory: { countries: territory.countries, level },
      weights: effective.weights,
      constraints: effective.constraintsPayload,
      min_data_coverage: coverage.min_data_coverage,
      snapshot_id: catalog?.snapshot.snapshot_id,
    };

    try {
      const next = await api.analyze(payload, controller.signal);
      if (controller.signal.aborted) return;
      const sameScope = territory.id === analyzedTerritoryId && level === analyzedLevel;
      setAnalyzedTerritoryId(territory.id);
      setAnalysis(next);
      setDetails({});
      setDetailError('');
      setSelected((id) => sameScope && next.results.some((item) => item.region_id === id) ? id : null);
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

  const levelLoading = Boolean(catalog && !currentLevelData && !loadError);
  const coverageLoading = levelLoading || Boolean(coverageKey && !coverage && !coverageError);
  const mode = analysis?.data_mode ?? catalog?.snapshot.data_mode;
  const sufficient = results.filter((item) => item.score !== null).length;
  const activeProfile = catalog?.profiles.find((item) => item.id === analysis?.profile_id);
  const activeSubtype = activeProfile?.subtypes?.find((sub) => sub.id === analysis?.subtype_id) ?? null;
  const activeHeadingLabel = activeProfile
    ? `${activeProfile.name}${activeSubtype ? ` (${activeSubtype.name})` : ''}`
    : analysis?.profile_id ?? '';

  const openComparison = () => { setDetailError(''); setComparisonOpen(true); };
  const closeDetail = () => { setSelected(null); setMobilePanel('map'); };
  const compareRegion = (id: string) => { setDetailError(''); setCompared((list) => toggleRegion(list, id)); };

  return <div className="application">
    <header className="topbar">
      <div className="brand"><div className="brand-mark"><Compass size={25} /></div><div><strong>SiteOptima</strong><small>Inteligencia territorial</small></div></div>
      <div className="snapshot-label" title={catalog?.snapshot.snapshot_id}><Database size={14} />
        {catalog ? `NUTS ${catalog.snapshot.geography_version.replace(/^NUTS[\s-]*/i, '')} · Nivel ${displayedLevel}` : 'Catálogo territorial'}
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
          <button aria-pressed={tab === 'ranking'} onClick={() => setTab('ranking')}><Layers3 size={16} /> Ranking {analysis && <span>{analysis.results.length}</span>}</button>
        </div>
        <div className="sidebar-content">
          {tab === 'configuration' ? profile && catalog && effective ? <Configurator
            profiles={catalog.profiles}
            profile={profile}
            subtypeId={subtypeId}
            answers={answers}
            manualWeights={manualWeights}
            manualConstraints={manualConstraints}
            effective={effective}
            territory={territory}
            territories={territories}
            level={level}
            coverage={coverage}
            coverageLoading={coverageLoading}
            busy={busy}
            hasAnalysis={Boolean(analysis)}
            pickProfile={selectProfile}
            pickSubtype={selectSubtype}
            pickTerritory={(id) => { cancelAnalysis(); setSelected(null); setTerritoryId(id); }}
            pickLevel={changeLevel}
            updateAnswer={(qId, val) => { cancelAnalysis(); setAnswers((prev) => ({ ...prev, [qId]: val })); }}
            resetAnswers={() => { cancelAnalysis(); setAnswers(defaultAnswers(profile, subtypeId)); }}
            setManualWeight={(mId, val) => { cancelAnalysis(); setManualWeights((prev) => ({ ...prev, [mId]: val })); }}
            clearManualWeight={(mId) => {
              cancelAnalysis();
              setManualWeights((prev) => {
                const copy = { ...prev };
                delete copy[mId];
                return copy;
              });
            }}
            setManualConstraint={(mId, val) => { cancelAnalysis(); setManualConstraints((prev) => ({ ...prev, [mId]: val })); }}
            clearManualConstraint={(mId) => {
              cancelAnalysis();
              setManualConstraints((prev) => {
                const copy = { ...prev };
                delete copy[mId];
                return copy;
              });
            }}
            resetAllManualOverrides={() => { cancelAnalysis(); setManualWeights({}); setManualConstraints({}); }}
            applyProposal={applyProposal}
            run={runAnalysis}
          /> : <p className="muted" role="status">{loadError ? 'Catálogo no disponible.' : 'Cargando perfiles y territorios…'}</p>
            : <Ranking results={analysis?.results ?? emptyResults} selected={selected} compared={compared} onSelect={selectRegion} onCompare={compareRegion} />}
          {coverageError && tab === 'configuration' && <p className="error-box" role="alert">{coverageError}</p>}
          {error && <p className="error-box" role="alert">{error}</p>}
          {tab === 'ranking' && !!compared.length && <button className="primary-button compare-open" onClick={openComparison}>
            <BarChart3 size={17} /> Comparar regiones ({compared.length}/3)</button>}
        </div>
      </aside>
      <section className="map-section" aria-label="Resultados en el mapa">
        <div className="map-heading">
          <div><span className="map-kicker"><MapPinned size={15} /> MAPA TERRITORIAL · NUTS {displayedLevel}</span>
            <h2>{displayedTerritory?.name ?? 'UE-27 + Noruega'}</h2>
            <p>{analysis && !showPreview ? `${activeHeadingLabel} · ${sufficient} de ${results.length} regiones con puntuación`
              : 'Configura el análisis para ver la idoneidad regional.'}</p></div>
          {analysis && !showPreview && <div className="map-stat"><strong>{percent(results.length ? sufficient / results.length : 0)}</strong><small>regiones puntuadas</small></div>}
        </div>
        <RegionMap geography={geography} subregionsGeography={levels[3]?.geography} level={displayedLevel}
          results={results} selected={selected} onSelect={selectRegion} onLevelChange={changeLevel} />
        <footer className="map-footer">
          <span>Evaluación preliminar para orientar el estudio de ubicaciones.</span>
          {analysis && <span title={`Perfil v${analysis.profile_version} · Algoritmo v${analysis.algorithm_version}`}>{analysis.snapshot_id}</span>}
        </footer>
      </section>
      {selectedResult && <RegionPanel selected={selectedResult} level={displayedLevel} subregions={selectedSubregions}
        activeProfile={activeProfile} activeSubtype={activeSubtype}
        detail={details[selectedResult.region_id]} busy={!details[selectedResult.region_id] && !detailError}
        error={detailError || undefined} compared={compared} close={closeDetail} compare={compareRegion} />}
    </main>

    <dialog className="comparison-overlay" ref={comparisonDialog} aria-label="Comparación regional"
      onCancel={(event) => { event.preventDefault(); setComparisonOpen(false); }}>
      {comparisonOpen && <Comparator details={compared.flatMap((id) => details[id] ? [details[id]] : [])}
        busy={Boolean(compared.length >= 2 && missingDetailKey && !detailError)} close={() => setComparisonOpen(false)} error={detailError || undefined} />}
    </dialog>
  </div>;
}

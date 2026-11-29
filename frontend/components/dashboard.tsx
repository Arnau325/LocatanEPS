'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { BarChart3, Compass, Database, FlaskConical, Layers3, MapPinned, SlidersHorizontal, TriangleAlert, X } from 'lucide-react';
import { api, type Analysis, type Coverage, type Detail, type Geography, type MapColorMode, type NutsLevel, type Profile, type Snapshot, type Territory } from '../lib/api/client';
import { defaultAnswers, resolveEffectiveConfiguration, type AnswerDraft, type ConstraintDraft } from '../lib/presets';
import { coverageReason, percent, toggleRegion } from '../lib/results';
import { Configurator, type ProposalSelection } from './configurator';
import { RegionMap } from './region-map';
import { Comparator, Ranking, RegionPanel } from './result-panels';

type BaseCatalog = { profiles: Profile[]; snapshot: Snapshot };
type LevelCatalog = { territories: Territory[]; geography: Geography };
type Selection = 'configuration' | 'ranking';
const emptyResults: Analysis['results'] = [];
const LIVE_REFRESH_MS = 5_000;
const message = (error: unknown) => error instanceof Error ? error.message : 'Ocurrió un error inesperado.';

export function Dashboard() {
  const [catalog, setCatalog] = useState<BaseCatalog>();
  const [levels, setLevels] = useState<Partial<Record<NutsLevel, LevelCatalog>>>({});
  const [loadError, setLoadError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const [profileId, setProfileId] = useState('');
  const [subtypeId, setSubtypeId] = useState<string | null>(null);
  const [sustainabilityEnabled, setSustainabilityEnabled] = useState(true);
  const [answers, setAnswers] = useState<AnswerDraft>({});
  const [manualWeights, setManualWeights] = useState<Record<string, number>>({});
  const [manualConstraints, setManualConstraints] = useState<ConstraintDraft>({});
  const [territoryId, setTerritoryId] = useState('');
  const [level, setLevel] = useState<NutsLevel>(2);
  const [mapLevel, setMapLevel] = useState<NutsLevel>();
  const [mapColorMode, setMapColorMode] = useState<MapColorMode>('global');
  const [mapOnly, setMapOnly] = useState(false);
  const [coverageState, setCoverageState] = useState<{ key: string; value?: Coverage; error?: string }>();
  const [analysis, setAnalysis] = useState<Analysis>();
  const [liveRefreshError, setLiveRefreshError] = useState('');
  const [analyzedTerritoryId, setAnalyzedTerritoryId] = useState('');
  const [analyzedCriteria, setAnalyzedCriteria] = useState<string[]>([]);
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
  const latestAnalysis = useRef<Analysis | undefined>(undefined);
  const comparisonDialog = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    api.snapshot(signal).then((snapshot) => Promise.all([
      api.profiles(signal),
      api.territories(2, signal, snapshot.snapshot_id),
      api.geography(2, signal, snapshot.snapshot_id),
      api.territories(3, signal, snapshot.snapshot_id),
      api.geography(3, signal, snapshot.snapshot_id),
    ]).then(([allProfiles, territories2, geography2, territories3, geography3]) => {
      if (signal.aborted) return;
      const profiles = allProfiles.filter((item) => snapshot.live || item.id.endsWith('_locatan') === (snapshot.data_mode === 'real'));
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
      const europeanTerritory = snapshot.live || snapshot.data_mode === 'fixture'
        ? territories2.find((item) => item.id === 'EU27_NO' && item.enabled)
        : undefined;
      setTerritoryId(europeanTerritory?.id
        ?? territories2.find((item) => item.id === 'ES' && item.enabled)?.id
        ?? territories2.find((item) => item.id === 'ES')?.id
        ?? territories2.find((item) => item.id === 'EU27_NO' && item.enabled)?.id
        ?? territories2.find((item) => item.enabled)?.id ?? '');
    }))
      .catch((reason: unknown) => { if (!signal.aborted) setLoadError(message(reason)); });
    return () => { controller.abort(); request.current?.abort(); };
  }, [attempt]);

  const currentLevelData = levels[level];
  useEffect(() => {
    if (!catalog || currentLevelData) return;
    const controller = new AbortController();
    const { signal } = controller;
    Promise.all([
      api.territories(level, signal, catalog.snapshot.snapshot_id),
      api.geography(level, signal, catalog.snapshot.snapshot_id),
    ])
      .then(([territories, geography]) => {
        if (signal.aborted) return;
        setLevels((previous) => ({ ...previous, [level]: { territories, geography } }));
        setTerritoryId((current) => territories.some((item) => item.id === current && item.enabled)
          ? current
          : territories.find((item) => item.id === 'ES' && item.enabled)?.id
            ?? territories.find((item) => item.id === 'ES')?.id
            ?? territories.find((item) => item.id === 'EU27_NO' && item.enabled)?.id
            ?? territories.find((item) => item.enabled)?.id ?? '');
      })
      .catch((reason: unknown) => { if (!signal.aborted) setLoadError(message(reason)); });
    return () => controller.abort();
  }, [catalog, currentLevelData, level]);

  useEffect(() => {
    if (comparisonOpen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key === 'Escape') {
        setMapOnly(false);
        return;
      }
      const target = event.target as HTMLElement | null;
      if (
        target
        && (target.isContentEditable
          || target.tagName === 'INPUT'
          || target.tagName === 'TEXTAREA'
          || target.tagName === 'SELECT')
      ) {
        return;
      }
      if (event.key === 'm' || event.key === 'M') {
        event.preventDefault();
        setMapOnly((prev) => !prev);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [comparisonOpen]);

  const territories = currentLevelData?.territories ?? [];
  const profile = catalog?.profiles.find((item) => item.id === profileId);
  const territory = territories.find((item) => item.id === territoryId);
  const snapshotId = catalog?.snapshot.snapshot_id;

  const effective = useMemo(
    () => profile
      ? resolveEffectiveConfiguration(profile, subtypeId, answers, manualWeights, manualConstraints, sustainabilityEnabled)
      : undefined,
    [profile, subtypeId, answers, manualWeights, manualConstraints, sustainabilityEnabled],
  );

  const coverageKey = profile && territory && snapshotId
    ? `${snapshotId}/${profile.id}/${subtypeId ?? 'base'}/${sustainabilityEnabled ? 's1' : 's0'}/${territory.id}/${level}`
    : '';
  const coverage = coverageState?.key === coverageKey ? coverageState.value : undefined;
  const coverageError = coverageState?.key === coverageKey ? coverageState.error : undefined;
  const live = catalog?.snapshot.live === true;
  const real = catalog?.snapshot.data_mode === 'real';
  const activeWeights = effective?.weights ?? {};
  const totalWeight = Object.values(activeWeights).reduce((total, weight) => total + weight, 0);
  const canAnalyze = live ? Boolean(territory?.enabled && totalWeight > 0) : Boolean(coverage && (real
    ? totalWeight > 0 && coverage.regions.some((region) =>
      (totalWeight - region.missing_metrics.reduce((sum, item) => sum + (activeWeights[item.metric_id] ?? 0), 0))
        / totalWeight + 1e-10 >= coverage.min_data_coverage)
    : coverage.enabled));
  useEffect(() => {
    if (live || !profile || !territory || !snapshotId) return;
    const controller = new AbortController();
    const { signal } = controller;
    api.coverage(profile.id, territory.countries, level, subtypeId, signal, snapshotId, sustainabilityEnabled)
      .then((value) => { if (!signal.aborted) setCoverageState({ key: coverageKey, value }); })
      .catch((reason: unknown) => { if (!signal.aborted) setCoverageState({ key: coverageKey, error: message(reason) }); });
    return () => controller.abort();
  }, [coverageKey, level, profile, subtypeId, sustainabilityEnabled, territory, snapshotId, live]);

  const analyzedLevel = analysis?.level ?? 2;
  const scopeChanged = Boolean(analysis && (territoryId !== analyzedTerritoryId || level !== analyzedLevel));
  const showPreview = tab === 'configuration' && scopeChanged;
  const results = analysis && !showPreview ? analysis.results : emptyResults;
  const displayedLevel = analysis && !showPreview ? analyzedLevel : level;
  const visibleMapLevel = mapLevel ?? displayedLevel;
  const displayedTerritories = levels[displayedLevel]?.territories ?? territories;
  const displayedTerritory = analysis && !showPreview
    ? displayedTerritories.find((item) => item.id === analyzedTerritoryId)
    : territory;
  const geometry = levels[visibleMapLevel]?.geography;
  const geography = useMemo(() => geometry && displayedTerritory ? {
    ...geometry,
    features: geometry.features.filter((feature) => displayedTerritory.countries.includes(feature.properties.country_code)),
  } : geometry, [geometry, displayedTerritory]);
  const provinceGeometry = levels[3]?.geography;
  const provincesGeography = useMemo(() => provinceGeometry && displayedTerritory ? {
    ...provinceGeometry,
    features: provinceGeometry.features.filter((feature) => displayedTerritory.countries.includes(feature.properties.country_code)),
  } : provinceGeometry, [provinceGeometry, displayedTerritory]);

  const subregionResults = showPreview ? emptyResults : analysis?.subregion_results ?? emptyResults;
  const awaitingData = !showPreview && analysis?.live && [...results, ...subregionResults].some((item) =>
    item.coverage_diagnostics?.some((reason) => reason.endsWith(':cache_pending')));
  const provinceResults = analyzedLevel === 3 ? results : subregionResults;
  const mapResults = visibleMapLevel === 3 ? provinceResults : analyzedLevel === 2 ? results : emptyResults;
  const selectedResult = results.find((item) => item.region_id === selected)
    ?? subregionResults.find((item) => item.region_id === selected);
  const selectedLevel: NutsLevel = subregionResults.some((item) => item.region_id === selected) ? 3 : displayedLevel;
  const selectedCoverage = !analysis && coverage?.regions.find((item) => item.region_id === selected);
  const selectedSubregions = useMemo(
    () => displayedLevel === 2 && selectedResult && selectedLevel === 2 && levels[3]?.geography
      ? levels[3].geography.features
        .filter((feature) => feature.properties.region_id.startsWith(selectedResult.region_id))
        .map((feature) => ({ id: feature.properties.region_id, name: feature.properties.name }))
      : [],
    [displayedLevel, levels, selectedLevel, selectedResult],
  );
  const selectedSubregionDiagnostics = useMemo(
    () => selectedLevel === 2 && selectedResult
      ? subregionResults
        .filter((item) => item.region_id.startsWith(selectedResult.region_id))
        .flatMap((item) => item.coverage_diagnostics ?? [])
      : [],
    [selectedLevel, selectedResult, subregionResults],
  );
  const missingDetailKey = [...new Set([...(selectedResult ? [selectedResult.region_id] : []), ...(comparisonOpen ? compared : [])])]
    .filter((id) => !details[id]).join(',');
  const analysisId = analysis?.analysis_id;
  const refreshLive = Boolean(analysis?.live && !showPreview);

  useEffect(() => {
    if (!analysisId || !refreshLive) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;

    async function refresh(id: string) {
      try {
        if (document.visibilityState === 'visible') {
          const next = await api.analysis(id, signal);
          const previous = latestAnalysis.current;
          if (signal.aborted || previous?.analysis_id !== id) return;
          setLiveRefreshError('');
          if (JSON.stringify(previous) !== JSON.stringify(next)) {
            latestAnalysis.current = next;
            setAnalysis(next);
            setDetails({});
            setDetailError('');
          }
        }
      } catch {
        if (!signal.aborted) setLiveRefreshError('No se pudo actualizar el mapa. Se volverá a intentar.');
      } finally {
        if (!signal.aborted && latestAnalysis.current?.analysis_id === id) {
          timer = window.setTimeout(() => { void refresh(id); }, LIVE_REFRESH_MS);
        }
      }
    }

    timer = window.setTimeout(() => { void refresh(analysisId); }, LIVE_REFRESH_MS);
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [analysisId, refreshLive]);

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
  }, [analysisId, missingDetailKey, analysis]);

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

  function toggleSustainability(nextEnabled: boolean) {
    cancelAnalysis();
    setSustainabilityEnabled(nextEnabled);
    if (!nextEnabled) setMapColorMode('global');
    if (effective) {
      const sustIds = new Set(
        effective.model.criteria.filter((c) => c.pillar === 'sustainability').map((c) => c.metric_id),
      );
      setManualWeights((prev) => {
        const copy = { ...prev };
        for (const id of sustIds) delete copy[id];
        return copy;
      });
    }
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
    const baseline = resolveEffectiveConfiguration(
      targetProfile,
      targetSubtype,
      baseAns,
      {},
      {},
      selection.sustainabilityEnabled,
    );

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
    setSustainabilityEnabled(selection.sustainabilityEnabled);
    if (!selection.sustainabilityEnabled) setMapColorMode('global');
    setAnswers(baseAns);
    setManualWeights(nextManualWeights);
    setManualConstraints(nextManualConstraints);
  }

  function selectRegion(id: string | null) {
    setDetailError('');
    setSelected(id);
    if (!mapOnly && id && (results.some((item) => item.region_id === id)
      || subregionResults.some((item) => item.region_id === id)
      || coverage?.regions.some((item) => item.region_id === id))) {
      setMobilePanel('detail');
    }
  }

  function selectRankedRegion(id: string) {
    selectRegion(id);
    setMobilePanel('map');
  }

  function changeLevel(nextLevel: NutsLevel) {
    if (nextLevel === level && mapLevel === undefined && (!analysis || !scopeChanged)) return;
    cancelAnalysis();
    setSelected(null);
    setMapLevel(undefined);
    setLevel(nextLevel);
    if (analysis && nextLevel !== analyzedLevel) {
      setTab('configuration');
    }
  }

  async function runAnalysis() {
    if (!profile || !effective || !territory || !canAnalyze) return;
    cancelAnalysis();
    const controller = new AbortController();
    request.current = controller;
    setBusy(true);
    const payload = {
      profile_id: profile.id,
      subtype_id: subtypeId,
      sustainability_enabled: sustainabilityEnabled,
      answers: Object.keys(effective.answersPayload).length > 0 ? effective.answersPayload : null,
      territory: { countries: territory.countries, level },
      weights: effective.weights,
      constraints: effective.constraintsPayload,
      use_questionnaire_constraints: false,
      min_data_coverage: coverage?.min_data_coverage ?? 0.45,
      snapshot_id: coverage?.snapshot_id ?? snapshotId,
    };

    try {
      const next = await api.analyze(payload, controller.signal);
      if (controller.signal.aborted) return;
      const sameScope = territory.id === analyzedTerritoryId && level === analyzedLevel;
      setAnalyzedTerritoryId(territory.id);
      setAnalyzedCriteria(effective.model.criteria.filter(({ metric_id }) => payload.weights[metric_id] > 0).map(({ label }) => label));
      latestAnalysis.current = next;
      setAnalysis(next);
      setLiveRefreshError('');
      setMapLevel(undefined);
      setDetails({});
      setDetailError('');
      const availableIds = new Set([
        ...next.results.map((item) => item.region_id),
        ...(next.subregion_results ?? []).map((item) => item.region_id),
      ]);
      setSelected((id) => sameScope && id && availableIds.has(id) ? id : null);
      setCompared((list) => list.filter((id) => availableIds.has(id)));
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
  const coverageLoading = !live && (levelLoading || Boolean(coverageKey && !coverage && !coverageError));
  const mode = analysis?.data_mode ?? catalog?.snapshot.data_mode;
  const sufficient = results.filter((item) => item.score !== null).length;
  const activeProfile = catalog?.profiles.find((item) => item.id === analysis?.profile_id);
  const activeSubtype = activeProfile?.subtypes?.find((sub) => sub.id === analysis?.subtype_id) ?? null;
  const activeHeadingLabel = activeProfile
    ? `${activeProfile.name}${activeSubtype ? ` (${activeSubtype.name})` : ''}`
    : analysis?.profile_id ?? '';
  const hasSustainabilityLayer = Boolean(
    analysis
    && !showPreview
    && [...results, ...subregionResults].some((item) => (item.sustainability_weight ?? 0) > 0 && item.sustainability_score != null),
  );
  const effectiveMapColorMode: MapColorMode = hasSustainabilityLayer ? mapColorMode : 'global';
  const partialLiveCriteria = Boolean(
    analysis?.live && activeProfile && analyzedCriteria.length < (activeSubtype?.criteria ?? activeProfile.criteria).length,
  );
  const liveStatusMessage = refreshLive && (liveRefreshError || awaitingData)
    ? (liveRefreshError || 'Descargando datos en segundo plano…')
    : '';

  const openComparison = () => { setDetailError(''); setComparisonOpen(true); };
  const closeDetail = () => { setSelected(null); setMobilePanel('map'); };
  const compareRegion = (id: string) => { setDetailError(''); setCompared((list) => toggleRegion(list, id)); };

  return (
    <div className="application" data-map-only={mapOnly ? 'true' : 'false'}>
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark"><Compass size={19} /></div>
          <strong>SiteOptima</strong>
        </div>
        <div className="topbar-meta">
          {mode === 'fixture' && (
            <span className="demo-pill" title="Los indicadores provienen del conjunto de demostración">
              <FlaskConical size={13} />
              <strong>Modo demostración</strong>
            </span>
          )}
          <div className="snapshot-label" title={catalog?.snapshot.snapshot_id}>
            <Database size={13} />
            {catalog ? `NUTS ${catalog.snapshot.geography_version.replace(/^NUTS[\s-]*/i, '')} · N${displayedLevel}` : 'NUTS'}
          </div>
        </div>
      </header>

      {loadError && !mapOnly && (
        <div className="page-alert error-box" role="alert">
          <TriangleAlert size={17} /> {loadError}
          <button className="text-button" onClick={() => { setLoadError(''); setAttempt((value) => value + 1); }}>Reintentar</button>
        </div>
      )}

      <nav className="mobile-nav" aria-label="Vista móvil">
        <button aria-pressed={mobilePanel === 'side'} onClick={() => setMobilePanel('side')}>Configuración y ranking</button>
        <button aria-pressed={mobilePanel === 'map'} onClick={() => setMobilePanel('map')}>Mapa</button>
        <button aria-pressed={mobilePanel === 'detail'} disabled={!selectedResult && !selectedCoverage} onClick={() => setMobilePanel('detail')}>Detalle</button>
      </nav>

      <main className="workspace" data-mobile-panel={mobilePanel}>
        <aside className="sidebar">
          <div className="sidebar-tabs" aria-label="Panel de análisis">
            <button aria-pressed={tab === 'configuration'} onClick={() => setTab('configuration')}><SlidersHorizontal size={15} /> Configuración</button>
            <button aria-pressed={tab === 'ranking'} onClick={() => setTab('ranking')}><Layers3 size={15} /> Ranking {analysis && <span>{analysis.results.length}</span>}</button>
          </div>
          <div className="sidebar-content">
            {tab === 'configuration' ? profile && catalog && effective ? <Configurator
              profiles={catalog.profiles}
              profile={profile}
              subtypeId={subtypeId}
              sustainabilityEnabled={sustainabilityEnabled}
              answers={answers}
              manualWeights={manualWeights}
              manualConstraints={manualConstraints}
              effective={effective}
              territory={territory}
              territories={territories}
              level={level}
              coverage={coverage}
              coverageLoading={coverageLoading}
              canAnalyze={canAnalyze}
              live={live}
              busy={busy}
              hasAnalysis={Boolean(analysis)}
              pickProfile={selectProfile}
              pickSubtype={selectSubtype}
              toggleSustainability={toggleSustainability}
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
            /> : <p className="muted" role="status">{loadError ? 'Catálogo no disponible.' : 'Cargando…'}</p>
              : <Ranking results={analysis?.results ?? emptyResults} selected={selected} compared={compared} onSelect={selectRankedRegion} onCompare={compareRegion} />}
            {coverageError && tab === 'configuration' && <p className="error-box" role="alert">{coverageError}</p>}
            {error && <p className="error-box" role="alert">{error}</p>}
            {tab === 'ranking' && !!compared.length && <button className="primary-button compare-open" onClick={openComparison}>
              <BarChart3 size={17} /> Comparar regiones ({compared.length}/3)</button>}
          </div>
        </aside>

        <section className="map-section" aria-label="Resultados en el mapa">
          <div className="map-heading">
            <div className="map-title-row">
              <MapPinned size={15} className="map-pin-icon" aria-hidden="true" />
              <h2>{displayedTerritory?.name ?? 'UE-27 + Noruega'}</h2>
              <span className="map-nuts-pill">NUTS {visibleMapLevel}</span>
            </div>
            {analysis && !showPreview && (
              <span className="map-summary-pill">
                {activeHeadingLabel} · {sufficient}/{results.length} puntuadas
              </span>
            )}
          </div>

          {(partialLiveCriteria || liveStatusMessage) && (
            <p className="map-footer" role={liveStatusMessage ? 'status' : undefined}>
              {liveStatusMessage || `Evaluado con ${analyzedCriteria.join(', ')}.`}
            </p>
          )}

          <RegionMap
            geography={geography}
            subregionsGeography={provincesGeography}
            level={visibleMapLevel}
            colorMode={effectiveMapColorMode}
            hasSustainabilityLayer={hasSustainabilityLayer}
            mapOnly={mapOnly}
            onColorModeChange={setMapColorMode}
            onToggleMapOnly={() => setMapOnly((prev) => !prev)}
            results={mapResults}
            subregionResults={provinceResults}
            coverage={!analysis && visibleMapLevel === level ? coverage?.regions : undefined}
            selected={selected}
            onSelect={selectRegion}
            onLevelChange={(nextLevel) => {
              if (nextLevel === visibleMapLevel) return;
              if (!analysis || showPreview) {
                changeLevel(nextLevel);
                return;
              }
              setSelected(null);
              setMapLevel(nextLevel);
            }}
          />
        </section>

        {!mapOnly && selectedResult && (
          <RegionPanel
            selected={selectedResult}
            level={selectedLevel}
            subregions={selectedSubregions}
            subregionDiagnostics={selectedSubregionDiagnostics}
            activeProfile={activeProfile}
            activeSubtype={activeSubtype}
            detail={details[selectedResult.region_id]}
            busy={!details[selectedResult.region_id] && !detailError}
            error={detailError || undefined}
            compared={compared}
            close={closeDetail}
            compare={compareRegion}
          />
        )}

        {!mapOnly && selectedCoverage && (
          <section className="detail-panel" aria-label="Detalle regional">
            <div className="panel-heading">
              <h2>{geography?.features.find(({ properties }) => properties.region_id === selected)?.properties.name ?? selected}</h2>
              <button className="icon-button" aria-label="Cerrar detalle" onClick={closeDetail}><X size={18} /></button>
            </div>
            <p>{selectedCoverage.eligible ? 'Región evaluable' : 'Datos insuficientes'} · {percent(selectedCoverage.data_coverage)} de cobertura</p>
            {selectedCoverage.missing_metrics.length > 0 && (
              <details open className="load-errors-panel" aria-label="Errores de carga e incidencias">
                <summary>
                  <TriangleAlert size={14} aria-hidden="true" />
                  <span>Errores de carga y datos faltantes ({selectedCoverage.missing_metrics.length})</span>
                </summary>
                <ul>
                  {selectedCoverage.missing_metrics.map((metric) => (
                    <li key={metric.metric_id}>
                      <strong>{metric.label}</strong> · <span>{coverageReason(metric.status, metric.quality_flags)}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
        )}
      </main>

      <dialog className="comparison-overlay" ref={comparisonDialog} aria-label="Comparación regional"
        onCancel={(event) => { event.preventDefault(); setComparisonOpen(false); }}>
        {comparisonOpen && <Comparator details={compared.flatMap((id) => details[id] ? [details[id]] : [])}
          busy={Boolean(compared.length >= 2 && missingDetailKey && !detailError)} close={() => setComparisonOpen(false)} error={detailError || undefined} />}
      </dialog>
    </div>
  );
}

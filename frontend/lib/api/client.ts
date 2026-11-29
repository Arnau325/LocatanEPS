import type { components } from '../../types/generated';

type Schemas = components['schemas'];
export type Profile = Schemas['ProfileView'];
export type Subtype = Schemas['SubtypeView'];
export type Criterion = Schemas['CriterionView'];
export type ConstraintDef = Schemas['ConstraintView'];
export type ProfileQuestion = Schemas['ProfileQuestion'];
export type UnmeasurableIndicator = Schemas['UnmeasurableIndicator'];
export type Analysis = Schemas['Analysis'];
export type AnalysisRequest = Schemas['AnalysisRequest'];
export type Coverage = Schemas['Coverage'];
export type RegionCoverage = Schemas['RegionCoverage'];
export type Territory = Schemas['TerritoryOption'];
export type Snapshot = Schemas['SnapshotSummary'];
export type Geography = Schemas['GeoCollection'];
export type Region = Schemas['RegionResult'];
export type Detail = Schemas['RegionDetail'];
export type RequirementProposal = Schemas['RequirementProposal'];
export type AlternativePreset = Schemas['AlternativePreset'];
export type NutsLevel = 2 | 3;
export type MapColorMode = 'global' | 'sustainability';

const base = (process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1').replace(/\/$/, '');
const fixtureOnly = process.env.NEXT_PUBLIC_USE_MOCKS === 'true';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(base + path, options);
  } catch (error) {
    if (options?.signal?.aborted) throw error;
    throw new Error('No se pudo conectar con el servicio. Vuelve a intentarlo.');
  }

  if (!response.ok) {
    const body: { error?: { code?: string; message?: string } } | null = await response.json().catch(() => null);
    const error = body?.error;
    if (error?.code === 'VALIDATION_ERROR') {
      throw new Error('Revisa las opciones seleccionadas y vuelve a intentarlo.');
    }
    if (error?.code === 'ANALYSIS_NOT_FOUND') {
      throw new Error('Este análisis ya no está disponible. Vuelve a ejecutarlo.');
    }
    if (error?.code === 'TOO_MANY_REGIONS') {
      throw new Error('Selecciona un territorio más pequeño para continuar.');
    }
    if (error?.code === 'INVALID_ANALYSIS') {
      throw new Error('Revisa los criterios, sus pesos y los requisitos antes de volver a ejecutar el análisis.');
    }
    if (error?.code === 'UNSUPPORTED_TERRITORY' || error?.code === 'INSUFFICIENT_GEOGRAPHY') {
      throw new Error('No hay datos suficientes para analizar este territorio con las opciones actuales.');
    }
    if (response.status >= 500 || !error?.message || error.code === 'HTTP_ERROR') {
      throw new Error('No se pudo completar la operación. Vuelve a intentarlo.');
    }
    throw new Error(error.message);
  }

  return response.json() as Promise<T>;
}

export const api = {
  profiles: (signal: AbortSignal) => request<Profile[]>('/profiles', { signal }),
  territories: (level: NutsLevel, signal: AbortSignal, snapshotId?: string) => request<Territory[]>(
    `/territories?level=${level}${snapshotId ? `&snapshot_id=${encodeURIComponent(snapshotId)}` : ''}`, { signal },
  ),
  geography: (level: NutsLevel, signal: AbortSignal, snapshotId?: string) => request<Geography>(
    `/regions?level=${level}${snapshotId ? `&snapshot_id=${encodeURIComponent(snapshotId)}` : ''}`, { signal },
  ),
  snapshot: async (signal: AbortSignal) => {
    const snapshot = await request<Snapshot>('/snapshots/current', { signal });
    if (fixtureOnly && snapshot.data_mode !== 'fixture') {
      throw new Error('La demostración no está disponible en este momento.');
    }
    return snapshot;
  },
  coverage: (
    profile: string,
    countries: string[],
    level: NutsLevel,
    subtypeId: string | null,
    signal: AbortSignal,
    snapshotId?: string,
    sustainabilityEnabled = true,
  ) => {
    const params = new URLSearchParams({
      profile_id: profile,
      country: countries.join(','),
      level: String(level),
      sustainability_enabled: String(sustainabilityEnabled),
    });
    if (subtypeId) params.set('subtype_id', subtypeId);
    if (snapshotId) params.set('snapshot_id', snapshotId);
    return request<Coverage>(`/coverage?${params}`, { signal });
  },
  analyze: (payload: AnalysisRequest, signal: AbortSignal) =>
    request<Analysis>('/analyses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    }),
  analysis: (analysisId: string, signal: AbortSignal) =>
    request<Analysis>(`/analyses/${encodeURIComponent(analysisId)}`, { signal, cache: 'no-store' }),
  detail: (analysisId: string, regionId: string, signal: AbortSignal) =>
    request<Detail>(`/analyses/${encodeURIComponent(analysisId)}/regions/${encodeURIComponent(regionId)}`, {
      signal, cache: 'no-store',
    }),
  parseRequirements: (description: string, signal: AbortSignal) =>
    request<RequirementProposal>('/requirements/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ description }),
      signal,
    }),
};

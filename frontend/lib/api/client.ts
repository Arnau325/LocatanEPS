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
export type Territory = Schemas['TerritoryOption'];
export type Snapshot = Schemas['SnapshotSummary'];
export type Geography = Schemas['GeoCollection'];
export type Region = Schemas['RegionResult'];
export type Detail = Schemas['RegionDetail'];
export type RequirementProposal = Schemas['RequirementProposal'];
export type AlternativePreset = Schemas['AlternativePreset'];
export type NutsLevel = 2 | 3;

const base = (process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000/api/v1').replace(/\/$/, '');
const fixtureOnly = process.env.NEXT_PUBLIC_USE_MOCKS === 'true';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(base + path, options);
  if (!response.ok) {
    const body: { error?: { message?: string } } | null = await response.json().catch(() => null);
    throw new Error(body?.error?.message ?? `El servidor respondió con el código ${response.status}.`);
  }

  return response.json() as Promise<T>;
}

export const api = {
  profiles: (signal: AbortSignal) => request<Profile[]>('/profiles', { signal }),
  territories: (level: NutsLevel, signal: AbortSignal) => request<Territory[]>(`/territories?level=${level}`, { signal }),
  geography: (level: NutsLevel, signal: AbortSignal) => request<Geography>(`/regions?level=${level}`, { signal }),
  snapshot: async (signal: AbortSignal) => {
    const snapshot = await request<Snapshot>('/snapshots/current', { signal });
    if (fixtureOnly && snapshot.data_mode !== 'fixture') {
      throw new Error('La interfaz está configurada para una API en modo demostración.');
    }
    return snapshot;
  },
  coverage: (profile: string, countries: string[], level: NutsLevel, subtypeId: string | null, signal: AbortSignal) => {
    const params = new URLSearchParams({ profile_id: profile, country: countries.join(','), level: String(level) });
    if (subtypeId) params.set('subtype_id', subtypeId);
    return request<Coverage>(`/coverage?${params}`, { signal });
  },
  analyze: (payload: AnalysisRequest, signal: AbortSignal) =>
    request<Analysis>('/analyses', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal,
    }),
  detail: (analysisId: string, regionId: string, signal: AbortSignal) =>
    request<Detail>(`/analyses/${encodeURIComponent(analysisId)}/regions/${encodeURIComponent(regionId)}`, { signal }),
  parseRequirements: (description: string, signal: AbortSignal) =>
    request<RequirementProposal>('/requirements/parse', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ description }),
      signal,
    }),
};

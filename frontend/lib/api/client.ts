import type { components } from '../../types/generated';

type Schemas = components['schemas'];
export type Profile = Schemas["ProfileView"];
export type Analysis = Schemas['Analysis'];
export type AnalysisRequest = Schemas['AnalysisRequest'];
export type Coverage = Schemas['Coverage'];
export type RegionCoverage = Schemas['RegionCoverage'];
export type Territory = Schemas['TerritoryOption'];
export type Snapshot = Schemas['SnapshotSummary'];
export type Geography = Schemas['GeoCollection'];
export type Region = Schemas['RegionResult'];
export type Detail = Schemas['RegionDetail'];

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
  territories: (signal: AbortSignal, snapshotId: string) =>
    request<Territory[]>(`/territories?snapshot_id=${encodeURIComponent(snapshotId)}`, { signal }),
  geography: (signal: AbortSignal, snapshotId: string) =>
    request<Geography>(`/regions?level=2&snapshot_id=${encodeURIComponent(snapshotId)}`, { signal }),
  snapshot: async (signal: AbortSignal) => {
    const snapshot = await request<Snapshot>('/snapshots/current', { signal });
    if (fixtureOnly && snapshot.data_mode !== 'fixture') {
      throw new Error('La interfaz está configurada para una API en modo demostración.');
    }
    return snapshot;
  },
  coverage: async (profile: string, countries: string[], snapshotId: string, signal: AbortSignal): Promise<Coverage> => {
    const params = new URLSearchParams({ profile_id: profile, country: countries.join(','), snapshot_id: snapshotId });
    const coverage = await request<Omit<Coverage, 'regions' | 'snapshot_id'> & Partial<Pick<Coverage, 'regions' | 'snapshot_id'>>>(
      `/coverage?${params}`, { signal },
    );
    return { ...coverage, regions: coverage.regions ?? [], snapshot_id: coverage.snapshot_id ?? snapshotId };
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
};

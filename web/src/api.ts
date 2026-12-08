import type {
  AlertsResponse,
  EvalResponse,
  HealthResponse,
  ParamsResponse,
  ReplayResetResponse,
  ReplayStatus,
  RunsResponse,
  SeriesResponse,
  TalkersResponse,
} from './types';

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { detail?: string };
      if (body && typeof body.detail === 'string') {
        detail = body.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return fetchJson<HealthResponse>('/api/health', { signal });
}

export function getRuns(signal?: AbortSignal): Promise<RunsResponse> {
  return fetchJson<RunsResponse>('/api/runs', { signal });
}

export function getSeries(
  params: {
    runId: string;
    linkId?: string;
    includeHistory?: boolean;
    limit?: number;
  },
  signal?: AbortSignal,
): Promise<SeriesResponse> {
  const qs = new URLSearchParams({ run_id: params.runId });
  if (params.linkId) qs.set('link_id', params.linkId);
  if (params.includeHistory) qs.set('include_history', 'true');
  if (params.limit) qs.set('limit', String(params.limit));
  return fetchJson<SeriesResponse>(`/api/series?${qs.toString()}`, { signal });
}

export function getAlerts(
  runId: string,
  linkId?: string,
  signal?: AbortSignal,
): Promise<AlertsResponse> {
  const qs = new URLSearchParams({ run_id: runId });
  if (linkId) qs.set('link_id', linkId);
  return fetchJson<AlertsResponse>(`/api/alerts?${qs.toString()}`, { signal });
}

export function getTalkers(
  runId: string,
  minutes = 15,
  limit = 10,
  signal?: AbortSignal,
): Promise<TalkersResponse> {
  const qs = new URLSearchParams({
    run_id: runId,
    minutes: String(minutes),
    limit: String(limit),
  });
  return fetchJson<TalkersResponse>(`/api/talkers?${qs.toString()}`, { signal });
}

export function getEval(signal?: AbortSignal): Promise<EvalResponse> {
  return fetchJson<EvalResponse>('/api/eval', { signal });
}

export function getParams(signal?: AbortSignal): Promise<ParamsResponse> {
  return fetchJson<ParamsResponse>('/api/params', { signal });
}

export function startReplay(body: {
  scenario: 'demo' | 'eval';
  seed: number;
  speed: number;
}): Promise<ReplayStatus> {
  return fetchJson<ReplayStatus>('/api/replay/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export function stopReplay(): Promise<ReplayStatus> {
  return fetchJson<ReplayStatus>('/api/replay/stop', { method: 'POST' });
}

export function resetReplay(runId?: string): Promise<ReplayResetResponse> {
  return fetchJson<ReplayResetResponse>('/api/replay/reset', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(runId ? { run_id: runId } : {}),
  });
}

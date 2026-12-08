import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function buildFetchMock(options?: {
  emptyRuns?: boolean;
  evalEmpty?: boolean;
  evalRowsOverride?: Array<{ method: string; metric: string; scope: string; value: number | null }>;
  liveMissing?: boolean;
  dbDown?: boolean;
}) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();

    if (url.startsWith('/api/health')) {
      return jsonResponse({
        status: 'ok',
        db: options?.dbDown ? 'unavailable' : 'ok',
        replay: {
          running: false,
          run_id: null,
          scenario: null,
          seed: null,
          speed: null,
          error: null,
        },
      });
    }

    if (options?.dbDown) {
      return jsonResponse({ detail: 'Database unavailable' }, 503);
    }

    if (url.startsWith('/api/runs')) {
      return jsonResponse({
        runs: options?.emptyRuns
          ? []
          : [
              {
                run_id: 'demo-7',
                source: 'synthetic',
                seed: 7,
                replay_start: '2026-01-03T00:00:00Z',
                started_at: '2026-01-03T14:38:00Z',
                link_id: 'uplink-sim',
                capacity_bps: 100_000_000,
                interval_s: 60,
                sample_count: 879,
                latest_time: '2026-01-03T14:38:00Z',
              },
            ],
      });
    }

    if (url.startsWith('/api/series')) {
      if (url.includes('run_id=live') && options?.liveMissing) {
        return jsonResponse({ detail: 'Unknown run_id: live' }, 404);
      }
      const isLive = url.includes('run_id=live');
      return jsonResponse({
        run_id: isLive ? 'live' : 'demo-7',
        link_id: isLive ? 'uplink-live' : 'uplink-sim',
        source: isLive ? 'live' : 'synthetic',
        synthetic: !isLive,
        capacity_bps: isLive ? 10_000_000 : 100_000_000,
        interval_s: isLive ? 15 : 60,
        sat_threshold: 0.95,
        replay_start: isLive ? null : '2026-01-03T00:00:00Z',
        samples: [
          { time: '2026-01-03T14:37:00Z', util: 0.835, bps: 83_500_000 },
          { time: '2026-01-03T14:38:00Z', util: 0.843, bps: 84_300_000 },
        ],
        forecasts: {
          forecast: {
            made_at: '2026-01-03T14:38:00Z',
            points: [
              {
                horizon: 15,
                target_time: '2026-01-03T14:53:00Z',
                util_pred: 0.954,
                util_low: 0.91,
                util_high: 0.998,
              },
            ],
          },
        },
        labels: isLive
          ? []
          : [{ kind: 'ramp', start_time: '2026-01-03T14:00:00Z', end_time: '2026-01-03T15:20:00Z' }],
      });
    }

    if (url.startsWith('/api/alerts')) {
      return jsonResponse({
        run_id: 'demo-7',
        alerts: [
          {
            run_id: 'demo-7',
            link_id: 'uplink-sim',
            method: 'forecast',
            kind: 'saturation_warning',
            raised_at: '2026-01-03T14:25:00Z',
            cleared_at: null,
            eta: '2026-01-03T14:53:00Z',
            value: 0.744,
            detail: {},
          },
        ],
        by_method: {
          forecast: [],
          linear: [],
          thr80_1: [],
          thr80_5: [],
          thr90_1: [],
          thr90_5: [],
          robust_z: [],
        },
      });
    }

    if (url.startsWith('/api/talkers')) {
      return jsonResponse({
        run_id: 'demo-7',
        window_minutes: 15,
        as_of: '2026-01-03T14:38:00Z',
        talkers: [
          {
            src_host: '192.0.2.200',
            dst_host: '198.51.100.200',
            proto: 6,
            dst_port: 873,
            octets: 450_000_000,
            packets: 375_000,
            share: 0.54,
          },
        ],
      });
    }

    if (url.startsWith('/api/eval')) {
      const defaultEvalRows = [
        { method: 'forecast', metric: 'events_total', scope: 'ramp', value: 40 },
        { method: 'forecast', metric: 'events_detected', scope: 'ramp', value: 40 },
        { method: 'forecast', metric: 'events_warned_before_onset', scope: 'ramp', value: 38 },
        { method: 'forecast', metric: 'median_lead_min', scope: 'ramp', value: 26.0 },
        { method: 'forecast', metric: 'p25_lead_min', scope: 'ramp', value: 19.0 },
        { method: 'forecast', metric: 'false_episodes_per_day', scope: 'all', value: 0.14 },
        { method: 'forecast', metric: 'false_alarm_min_per_day', scope: 'all', value: 1.8 },
        { method: 'forecast', metric: 'precision', scope: 'all', value: 0.92 },
        { method: 'forecast', metric: 'events_total', scope: 'step', value: 20 },
        { method: 'forecast', metric: 'events_detected', scope: 'step', value: 20 },
        { method: 'forecast', metric: 'events_warned_before_onset', scope: 'step', value: 0 },
        { method: 'forecast', metric: 'median_lead_min', scope: 'step', value: 0.0 },
        { method: 'thr80_1', metric: 'events_total', scope: 'ramp', value: 40 },
        { method: 'thr80_1', metric: 'events_detected', scope: 'ramp', value: 40 },
        { method: 'thr80_1', metric: 'events_warned_before_onset', scope: 'ramp', value: 38 },
        { method: 'thr80_1', metric: 'median_lead_min', scope: 'ramp', value: 19.0 },
        { method: 'thr80_1', metric: 'p25_lead_min', scope: 'ramp', value: 14.0 },
        { method: 'thr80_1', metric: 'false_episodes_per_day', scope: 'all', value: 2.57 },
        { method: 'thr80_1', metric: 'false_alarm_min_per_day', scope: 'all', value: 8.4 },
        { method: 'thr80_1', metric: 'precision', scope: 'all', value: 0.31 },
        { method: 'thr80_1', metric: 'events_total', scope: 'step', value: 20 },
        { method: 'thr80_1', metric: 'events_detected', scope: 'step', value: 20 },
        { method: 'thr80_1', metric: 'events_warned_before_onset', scope: 'step', value: 7 },
        { method: 'thr80_1', metric: 'median_lead_min', scope: 'step', value: 1.0 },
        { method: 'forecast', metric: 'mae_pp', scope: 'h15', value: 2.8 },
        { method: 'forecast', metric: 'mae_pp', scope: 'h30', value: 4.1 },
        { method: 'forecast', metric: 'mae_pp', scope: 'h60', value: 6.4 },
        { method: 'profile', metric: 'mae_pp', scope: 'h15', value: 6.3 },
        { method: 'profile', metric: 'mae_pp', scope: 'h30', value: 6.3 },
        { method: 'profile', metric: 'mae_pp', scope: 'h60', value: 6.3 },
        { method: 'robust_z', metric: 'anomaly_detection_rate', scope: 'all', value: 0.91 },
        { method: 'robust_z', metric: 'anomaly_median_delay_min', scope: 'all', value: 4.0 },
        { method: 'robust_z', metric: 'anomaly_false_episodes_per_day', scope: 'all', value: 0.29 },
        { method: 'robust_z', metric: 'anomaly_detection_rate', scope: 'offhours', value: 1.0 },
        { method: 'robust_z', metric: 'anomaly_detection_rate', scope: 'drop', value: 0.95 },
        { method: 'thr80_1', metric: 'anomaly_detection_rate', scope: 'all', value: 0.52 },
        { method: 'thr80_1', metric: 'anomaly_median_delay_min', scope: 'all', value: 18.0 },
        { method: 'thr80_1', metric: 'anomaly_false_episodes_per_day', scope: 'all', value: 2.57 },
      ];
      return jsonResponse({
        synthetic: true,
        rows: options?.evalEmpty ? [] : (options?.evalRowsOverride ?? defaultEvalRows),
      });
    }

    if (url.startsWith('/api/params')) {
      return jsonResponse({
        synthetic: {
          interval_s: 60,
          window: 30,
          horizon: 60,
          level_window: 5,
          phi: 0.99,
          warn_confirm: 3,
          warn_clear: 10,
          min_util: 0.5,
          anomaly_z: 4.0,
          anomaly_confirm: 3,
          mad_floor: 0.03,
          forecast_horizons: [15, 30, 60],
        },
        live: {
          interval_s: 15,
          window: 8,
          horizon: 16,
          level_window: 3,
          phi: 0.99,
          warn_confirm: 2,
          warn_clear: 4,
          min_util: 0.4,
          anomaly_z: 4.0,
          anomaly_confirm: 3,
          mad_floor: 0.05,
          forecast_horizons: [4, 8, 16],
        },
      });
    }

    if (url.startsWith('/api/replay/start') && init?.method === 'POST') {
      return jsonResponse({
        running: true,
        run_id: 'demo-7',
        scenario: 'demo',
        seed: 7,
        speed: 600,
        error: null,
      });
    }

    if (url.startsWith('/api/replay/reset') && init?.method === 'POST') {
      return jsonResponse({ reset: true, run_id: 'demo-7', running: false });
    }

    return jsonResponse({}, 404);
  });
}

describe('App dashboard', () => {
  beforeEach(() => {
    window.history.replaceState(null, '', '/');
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it('renders Replay screen with hero readout, honesty badge, controls, and top talkers', async () => {
    const fetchMock = buildFetchMock();
    vi.stubGlobal('fetch', fetchMock);

    render(<App />);

    expect(screen.getByRole('tab', { name: 'Replay' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Live' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'Evaluation' })).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'How it works' })).toBeInTheDocument();

    expect(await screen.findByText('Generated synthetic data · Replay mode')).toBeInTheDocument();
    expect(await screen.findByTestId('hero-readout-value')).toHaveTextContent('15 min');
    expect(screen.getByText('Link full in about')).toBeInTheDocument();
    expect(screen.getByText('192.0.2.200')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Play' }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        '/api/replay/start',
        expect.objectContaining({ method: 'POST' }),
      );
    });
  });

  it('shows Evaluation comparison, honest step limitation, and How it works diagram', async () => {
    vi.stubGlobal('fetch', buildFetchMock());
    render(<App />);

    fireEvent.click(screen.getByRole('tab', { name: 'Evaluation' }));
    expect(
      await screen.findByText('Offline evaluation · Generated synthetic benchmark'),
    ).toBeInTheDocument();
    expect(screen.getByText('Where our method loses')).toBeInTheDocument();
    expect(screen.getByText('Full saturation warning comparison')).toBeInTheDocument();
    expect(screen.getByText('26.0m / 19.0m')).toBeInTheDocument();
    expect(screen.getByText('91%')).toBeInTheDocument();
    expect(screen.getByText('100%')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: 'How it works' }));
    expect(
      await screen.findByText('How netmon works: two collectors, one database, causal models'),
    ).toBeInTheDocument();
    expect(screen.getByText('Step 1')).toBeInTheDocument();
    expect(screen.getByText('Step 4')).toBeInTheDocument();
    expect(await screen.findByText('30 / 60')).toBeInTheDocument();
  });

  it('reports honestly when a baseline beats forecast and handles empty Evaluation DB', async () => {
    vi.stubGlobal(
      'fetch',
      buildFetchMock({
        evalRowsOverride: [
          { method: 'forecast', metric: 'median_lead_min', scope: 'ramp', value: 12.0 },
          { method: 'forecast', metric: 'p25_lead_min', scope: 'ramp', value: 8.0 },
          { method: 'forecast', metric: 'false_episodes_per_day', scope: 'all', value: 0.3 },
          { method: 'forecast', metric: 'precision', scope: 'all', value: 0.8 },
          { method: 'forecast', metric: 'median_lead_min', scope: 'step', value: 0.0 },
          { method: 'thr80_1', metric: 'median_lead_min', scope: 'ramp', value: 20.0 },
          { method: 'thr80_1', metric: 'p25_lead_min', scope: 'ramp', value: 14.0 },
          { method: 'thr80_1', metric: 'false_episodes_per_day', scope: 'all', value: 1.5 },
          { method: 'thr80_1', metric: 'precision', scope: 'all', value: 0.5 },
          { method: 'thr80_1', metric: 'median_lead_min', scope: 'step', value: 1.0 },
          { method: 'forecast', metric: 'mae_pp', scope: 'h60', value: 8.5 },
          { method: 'profile', metric: 'mae_pp', scope: 'h60', value: 5.2 },
        ],
      }),
    );
    render(<App />);
    fireEvent.click(screen.getByRole('tab', { name: 'Evaluation' }));
    expect(await screen.findByText(/behind 80% \(1s\) at 20\.0 min/)).toBeInTheDocument();
    expect(screen.getByText(/Ramp median lead time:/)).toBeInTheDocument();
    expect(screen.getByText(/Profile only has lower error/)).toBeInTheDocument();

    cleanup();
    vi.stubGlobal('fetch', buildFetchMock({ emptyRuns: true, liveMissing: true, evalEmpty: true }));
    render(<App />);
    fireEvent.click(screen.getByRole('tab', { name: 'Evaluation' }));
    expect(
      await screen.findByText('No evaluation metrics stored in eval_results yet'),
    ).toBeInTheDocument();
  });

  it('renders designed empty states for Replay and Live', async () => {
    vi.stubGlobal('fetch', buildFetchMock({ emptyRuns: true, liveMissing: true }));
    render(<App />);

    expect(await screen.findByText('No replay samples loaded yet')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('tab', { name: 'Live' }));
    expect(await screen.findByText('Live virtual node is not streaming yet')).toBeInTheDocument();
    expect(screen.getByText(/docker compose --profile live up -d/)).toBeInTheDocument();
  });

  it('renders DB offline banner and status indicator when API returns 503', async () => {
    vi.stubGlobal('fetch', buildFetchMock({ dbDown: true }));
    render(<App />);
    expect(await screen.findByText('Connection issue')).toBeInTheDocument();
    expect(screen.getByText('DB unavailable')).toBeInTheDocument();
  });

  it('supports keyboard arrow navigation between tabs', async () => {
    vi.stubGlobal('fetch', buildFetchMock());
    render(<App />);
    const replayTab = screen.getByRole('tab', { name: 'Replay' });
    fireEvent.keyDown(replayTab, { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: 'Live' })).toHaveAttribute('aria-selected', 'true');
  });
});

import { describe, expect, it } from 'vitest';
import type { AlertRecord, SeriesResponse, TalkerRecord } from '../types';
import { deriveSaturationStory } from './format';

function makeSeries(overrides?: Partial<SeriesResponse>): SeriesResponse {
  return {
    run_id: 'demo-7',
    link_id: 'uplink-sim',
    source: 'synthetic',
    synthetic: true,
    capacity_bps: 100_000_000,
    interval_s: 60,
    sat_threshold: 0.95,
    replay_start: '2026-01-03T00:00:00Z',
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
    labels: [
      {
        kind: 'ramp',
        start_time: '2026-01-03T14:00:00Z',
        end_time: '2026-01-03T15:20:00Z',
      },
    ],
    ...overrides,
  };
}

const sampleTalkers: TalkerRecord[] = [
  {
    src_host: '192.0.2.200',
    dst_host: '198.51.100.200',
    proto: 6,
    dst_port: 873,
    octets: 450_000_000,
    packets: 375_000,
    share: 0.55,
  },
];

describe('deriveSaturationStory', () => {
  it('shows Link full in about N min before saturation onset', () => {
    const alerts: AlertRecord[] = [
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
    ];
    const summary = deriveSaturationStory(makeSeries(), alerts, sampleTalkers);
    expect(summary.state).toBe('warning');
    expect(summary.heroPrefix).toBe('Link full in about');
    expect(summary.heroValue).toBe('15 min');
    expect(summary.soWhatSentence).toContain('192.0.2.200:873');
  });

  it('transitions to actual lead time after saturation occurs', () => {
    const series = makeSeries({
      samples: [
        { time: '2026-01-03T14:53:00Z', util: 0.96, bps: 96_000_000 },
        { time: '2026-01-03T15:30:00Z', util: 0.42, bps: 42_000_000 },
      ],
      labels: [
        { kind: 'ramp', start_time: '2026-01-03T14:00:00Z', end_time: '2026-01-03T15:20:00Z' },
        { kind: 'saturation', start_time: '2026-01-03T14:53:00Z', end_time: '2026-01-03T15:20:00Z' },
      ],
    });
    const alerts: AlertRecord[] = [
      {
        run_id: 'demo-7',
        link_id: 'uplink-sim',
        method: 'forecast',
        kind: 'saturation_warning',
        raised_at: '2026-01-03T14:25:00Z',
        cleared_at: '2026-01-03T15:30:00Z',
        eta: '2026-01-03T14:53:00Z',
        value: 0.744,
        detail: {},
      },
      {
        run_id: 'demo-7',
        link_id: 'uplink-sim',
        method: 'thr90_1',
        kind: 'threshold',
        raised_at: '2026-01-03T14:46:00Z',
        cleared_at: '2026-01-03T15:17:00Z',
        eta: null,
        value: 0.904,
        detail: {},
      },
    ];
    const summary = deriveSaturationStory(series, alerts, sampleTalkers);
    expect(summary.state).toBe('post_saturation');
    expect(summary.heroPrefix).toBe('Actual lead time');
    expect(summary.heroValue).toBe('28 min');
    expect(summary.soWhatSentence).toContain('beat the 90% threshold by 21 min');
  });

  it('handles empty samples cleanly', () => {
    const summary = deriveSaturationStory(makeSeries({ samples: [] }), [], []);
    expect(summary.state).toBe('empty');
    expect(summary.heroValue).toBe('—');
  });

  it('uses actual live horizon and reports when another method warned earlier', () => {
    const liveSeries = makeSeries({
      run_id: 'live',
      link_id: 'uplink-live',
      source: 'live',
      synthetic: false,
      interval_s: 15,
      capacity_bps: 10_000_000,
      forecasts: {
        forecast: {
          made_at: '2026-01-03T14:38:00Z',
          points: [
            {
              horizon: 16,
              target_time: '2026-01-03T14:42:00Z',
              util_pred: 0.42,
              util_low: 0.38,
              util_high: 0.46,
            },
          ],
        },
      },
      labels: [],
    });
    const normal = deriveSaturationStory(liveSeries, [], []);
    expect(normal.state).toBe('normal');
    expect(normal.detailLine).toContain('4-min forecast peak');

    const satSeries = makeSeries({
      samples: [
        { time: '2026-01-03T14:53:00Z', util: 0.96, bps: 96_000_000 },
        { time: '2026-01-03T15:30:00Z', util: 0.42, bps: 42_000_000 },
      ],
      labels: [
        { kind: 'saturation', start_time: '2026-01-03T14:53:00Z', end_time: '2026-01-03T15:20:00Z' },
      ],
    });
    const alerts: AlertRecord[] = [
      {
        run_id: 'demo-7',
        link_id: 'uplink-sim',
        method: 'thr80_1',
        kind: 'threshold',
        raised_at: '2026-01-03T14:40:00Z',
        cleared_at: '2026-01-03T15:18:00Z',
        eta: null,
        value: 0.81,
        detail: {},
      },
    ];
    const post = deriveSaturationStory(satSeries, alerts, []);
    expect(post.soWhatSentence).toContain('warned 13 min earlier');
  });
});

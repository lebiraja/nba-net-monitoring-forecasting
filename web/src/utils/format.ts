import type {
  AlertRecord,
  ForecastCurve,
  LabelInterval,
  SamplePoint,
  SeriesResponse,
  TalkerRecord,
} from '../types';

export const METHOD_ORDER = [
  'forecast',
  'linear',
  'thr80_1',
  'thr80_5',
  'thr90_1',
  'thr90_5',
  'robust_z',
] as const;

export const METHOD_LABELS: Record<string, string> = {
  forecast: 'Forecast (ours)',
  linear: 'Linear baseline',
  thr80_1: '80% threshold (1 sample)',
  thr80_5: '80% threshold (5 samples)',
  thr90_1: '90% threshold (1 sample)',
  thr90_5: '90% threshold (5 samples)',
  robust_z: 'Anomaly (robust z)',
  persistence: 'Persistence baseline',
  profile: 'Daily profile only',
};

export const METHOD_SHORT_LABELS: Record<string, string> = {
  forecast: 'Forecast (ours)',
  linear: 'Linear',
  thr80_1: '80% (1s)',
  thr80_5: '80% (5s)',
  thr90_1: '90% (1s)',
  thr90_5: '90% (5s)',
  robust_z: 'Robust z',
  persistence: 'Persistence',
  profile: 'Profile only',
};

export const METHOD_VISUALS: Record<
  string,
  { color: string; symbol: 'diamond' | 'triangle' | 'rect' | 'circle' | 'roundRect'; shapeLabel: string }
> = {
  forecast: { color: '#0f766e', symbol: 'diamond', shapeLabel: 'Diamond' },
  linear: { color: '#475569', symbol: 'triangle', shapeLabel: 'Triangle' },
  thr80_1: { color: '#d97706', symbol: 'circle', shapeLabel: 'Circle' },
  thr80_5: { color: '#b45309', symbol: 'circle', shapeLabel: 'Filled circle' },
  thr90_1: { color: '#dc2626', symbol: 'rect', shapeLabel: 'Square' },
  thr90_5: { color: '#991b1b', symbol: 'rect', shapeLabel: 'Solid square' },
  robust_z: { color: '#1e293b', symbol: 'roundRect', shapeLabel: 'Rounded badge' },
};

export function formatMethodLabel(method: string): string {
  return METHOD_LABELS[method] ?? method;
}

export function formatMethodShort(method: string): string {
  return METHOD_SHORT_LABELS[method] ?? method;
}

export function formatKindLabel(kind: string): string {
  switch (kind) {
    case 'saturation_warning':
      return 'Saturation warning';
    case 'threshold':
      return 'Static threshold';
    case 'anomaly_high':
      return 'Anomaly (high)';
    case 'anomaly_low':
      return 'Anomaly (low)';
    case 'ramp':
      return 'Injected ramp';
    case 'step':
      return 'Sudden step';
    case 'offhours':
      return 'Off-hours spike';
    case 'drop':
      return 'Traffic drop';
    case 'benign_ramp':
      return 'Benign ramp';
    case 'benign_burst':
      return 'Benign burst';
    case 'saturation':
      return 'Saturation (>= 95%)';
    default:
      return kind.replace(/_/g, ' ');
  }
}

export function formatUtcTime(iso: string | null | undefined, includeSeconds = false): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const hh = String(d.getUTCHours()).padStart(2, '0');
  const mm = String(d.getUTCMinutes()).padStart(2, '0');
  if (!includeSeconds) return `${hh}:${mm}`;
  const ss = String(d.getUTCSeconds()).padStart(2, '0');
  return `${hh}:${mm}:${ss}`;
}

export function formatUtcDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return `${d.toISOString().slice(0, 10)} ${formatUtcTime(iso, true)} UTC`;
}

export function formatPercent(util: number | null | undefined, decimals = 1): string {
  if (util == null || !Number.isFinite(util)) return '—';
  return `${(util * 100).toFixed(decimals)}%`;
}

export function formatBps(bps: number | null | undefined): string {
  if (bps == null || !Number.isFinite(bps)) return '—';
  if (bps >= 1e9) return `${(bps / 1e9).toFixed(2)} Gbps`;
  if (bps >= 1e6) return `${(bps / 1e6).toFixed(1)} Mbps`;
  if (bps >= 1e3) return `${(bps / 1e3).toFixed(0)} kbps`;
  return `${bps.toFixed(0)} bps`;
}

export function formatBytes(octets: number | null | undefined): string {
  if (octets == null || !Number.isFinite(octets)) return '—';
  if (octets >= 1e9) return `${(octets / 1e9).toFixed(2)} GB`;
  if (octets >= 1e6) return `${(octets / 1e6).toFixed(1)} MB`;
  if (octets >= 1e3) return `${(octets / 1e3).toFixed(1)} KB`;
  return `${octets} B`;
}

export function formatProtoPort(proto: number | null, port: number | null): string {
  const protoName =
    proto === 6 ? 'TCP' : proto === 17 ? 'UDP' : proto === 1 ? 'ICMP' : proto != null ? `P${proto}` : '—';
  return port != null ? `${protoName} / ${port}` : protoName;
}

export function formatAgeSeconds(iso: string | null | undefined, nowMs = Date.now()): string {
  if (!iso) return 'No samples yet';
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return 'Unknown';
  const diff = Math.max(0, Math.round((nowMs - t) / 1000));
  if (diff < 60) return `${diff} s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  return `${Math.floor(diff / 3600)} h ago`;
}

function detectSaturationRanges(
  samples: SamplePoint[],
  labels: LabelInterval[],
  threshold: number,
  intervalS: number,
): Array<{ startMs: number; endMs: number }> {
  const satLabels = labels
    .filter((l) => l.kind === 'saturation')
    .map((l) => ({ startMs: Date.parse(l.start_time), endMs: Date.parse(l.end_time) }))
    .filter((l) => Number.isFinite(l.startMs) && Number.isFinite(l.endMs));
  if (satLabels.length > 0) {
    return satLabels.sort((a, b) => a.startMs - b.startMs);
  }

  // Fallback for live mode or streaming runs where saturation label hasn't been written yet
  // Mirrors netmon.contracts.saturation_intervals (min_len=3, merge_gap=10)
  const rawRuns: Array<[number, number]> = [];
  let startIdx: number | null = null;
  for (let i = 0; i < samples.length; i += 1) {
    if (samples[i].util >= threshold) {
      if (startIdx === null) startIdx = i;
    } else if (startIdx !== null) {
      if (i - startIdx >= 3) rawRuns.push([startIdx, i - 1]);
      startIdx = null;
    }
  }
  if (startIdx !== null && samples.length - startIdx >= 3) {
    rawRuns.push([startIdx, samples.length - 1]);
  }
  if (rawRuns.length === 0) return [];

  const merged: Array<[number, number]> = [rawRuns[0]];
  for (let i = 1; i < rawRuns.length; i += 1) {
    const [s, e] = rawRuns[i];
    const [prevS, prevE] = merged[merged.length - 1];
    if (s - (prevE + 1) < 10) {
      merged[merged.length - 1] = [prevS, e];
    } else {
      merged.push([s, e]);
    }
  }
  const stepMs = (intervalS > 0 ? intervalS : 60) * 1000;
  return merged.map(([s, e]) => ({
    startMs: Date.parse(samples[s].time),
    endMs: Date.parse(samples[e].time) + stepMs,
  }));
}

function estimateForecastCrossingMs(
  curve: ForecastCurve | undefined,
  samples: SamplePoint[],
  threshold: number,
): number | null {
  if (!curve || curve.points.length === 0) return null;
  const madeAtMs = Date.parse(curve.made_at);
  let prevMs = madeAtMs;
  let prevUtil = samples.length > 0 ? samples[samples.length - 1].util : curve.points[0].util_pred;

  for (const pt of curve.points) {
    const ptMs = Date.parse(pt.target_time);
    if (pt.util_pred >= threshold) {
      if (prevUtil >= threshold) return prevMs;
      const denom = pt.util_pred - prevUtil;
      const frac = denom > 1e-6 ? Math.max(0, Math.min(1, (threshold - prevUtil) / denom)) : 1;
      return Math.round(prevMs + frac * (ptMs - prevMs));
    }
    prevMs = ptMs;
    prevUtil = pt.util_pred;
  }
  return null;
}

export interface MethodComparisonItem {
  method: string;
  label: string;
  raisedAt: string | null;
  clearedAt: string | null;
  eta: string | null;
  value: number | null;
  leadMin: number | null;
  episodeCount: number;
}

export interface SaturationSummary {
  state: 'empty' | 'normal' | 'warning' | 'saturated' | 'post_saturation';
  severity: 'ok' | 'warn' | 'critical' | 'neutral';
  badgeLabel: string;
  heroPrefix: string;
  heroValue: string;
  heroSuffix: string;
  detailLine: string;
  soWhatSentence: string;
  latestUtil: number | null;
  latestBps: number | null;
  latestTime: string | null;
  methodSummary: MethodComparisonItem[];
}

export function deriveSaturationStory(
  series: SeriesResponse | null,
  alerts: AlertRecord[],
  talkers: TalkerRecord[],
): SaturationSummary {
  if (!series || series.samples.length === 0) {
    return {
      state: 'empty',
      severity: 'neutral',
      badgeLabel: 'Awaiting samples',
      heroPrefix: 'No active telemetry',
      heroValue: '—',
      heroSuffix: '',
      detailLine: 'Start a replay or live capture to populate utilisation and forecast estimates.',
      soWhatSentence: 'Once samples arrive, this readout estimates time to 95% link saturation and records actual lead times.',
      latestUtil: null,
      latestBps: null,
      latestTime: null,
      methodSummary: [],
    };
  }

  const samples = series.samples;
  const latest = samples[samples.length - 1];
  const latestMs = Date.parse(latest.time);
  const satThreshold = series.sat_threshold || 0.95;
  const satRanges = detectSaturationRanges(samples, series.labels, satThreshold, series.interval_s);
  const latestSat = satRanges.length > 0 ? satRanges[satRanges.length - 1] : null;

  const forecastAlerts = alerts.filter((a) => a.method === 'forecast');
  const activeForecastAlert = forecastAlerts.find((a) => a.cleared_at === null) ?? null;
  const latestForecastAlert =
    forecastAlerts.length > 0 ? forecastAlerts[forecastAlerts.length - 1] : null;
  const forecastCurve = series.forecasts.forecast;
  const maxForecastH =
    forecastCurve && forecastCurve.points.length > 0
      ? Math.max(...forecastCurve.points.map((p) => p.horizon))
      : null;
  const forecastHorizonMin =
    maxForecastH != null ? Math.max(1, Math.round((maxForecastH * (series.interval_s || 60)) / 60)) : null;

  const topTalker = talkers.length > 0 ? talkers[0] : null;
  const talkerClause =
    topTalker && topTalker.share >= 0.28
      ? ` ${topTalker.src_host}:${topTalker.dst_port ?? '?'} accounts for ${(topTalker.share * 100).toFixed(0)}% of recent traffic.`
      : '';

  const methodSummary: MethodComparisonItem[] = METHOD_ORDER.map((method) => {
    const methodAlerts = alerts.filter((a) => a.method === method);
    const chosen =
      latestSat
        ? methodAlerts.find((a) => {
            const r = Date.parse(a.raised_at);
            return r >= latestSat.startMs - 120 * 60_000 && r <= latestSat.endMs;
          }) ?? methodAlerts[methodAlerts.length - 1]
        : methodAlerts[methodAlerts.length - 1];

    const leadMin =
      chosen && latestSat
        ? Math.max(0, Math.round((latestSat.startMs - Date.parse(chosen.raised_at)) / 60_000))
        : null;

    return {
      method,
      label: formatMethodShort(method),
      raisedAt: chosen ? chosen.raised_at : null,
      clearedAt: chosen ? chosen.cleared_at : null,
      eta: chosen ? chosen.eta : null,
      value: chosen ? chosen.value : null,
      leadMin,
      episodeCount: methodAlerts.length,
    };
  });

  // Case 1: Saturation already occurred or is occurring now
  if (latestSat !== null) {
    const isCurrentlySaturated = latest.util >= satThreshold || latestMs < latestSat.endMs;
    const matchedForecast =
      forecastAlerts.find((a) => {
        const r = Date.parse(a.raised_at);
        return r >= latestSat.startMs - 120 * 60_000 && r <= latestSat.endMs;
      }) ?? latestForecastAlert;

    const leadMin = matchedForecast
      ? Math.max(0, Math.round((latestSat.startMs - Date.parse(matchedForecast.raised_at)) / 60_000))
      : 0;

    const thr80 = methodSummary.find((m) => m.method === 'thr80_1');
    const thr90 = methodSummary.find((m) => m.method === 'thr90_1');
    const linearItem = methodSummary.find((m) => m.method === 'linear');
    const satStartStr = formatUtcTime(new Date(latestSat.startMs).toISOString());

    const earlierPeer = [linearItem, thr80, thr90]
      .filter((m): m is MethodComparisonItem => Boolean(m && m.leadMin != null && m.leadMin > leadMin))
      .sort((a, b) => (b.leadMin ?? 0) - (a.leadMin ?? 0))[0];

    let comparisonNote = '';
    if (earlierPeer && earlierPeer.leadMin != null) {
      comparisonNote = ` ${formatMethodShort(earlierPeer.method)} warned ${earlierPeer.leadMin - leadMin} min earlier (${earlierPeer.leadMin} min lead).`;
    } else if (thr90?.leadMin != null && leadMin > thr90.leadMin) {
      comparisonNote = ` That beat the 90% threshold by ${leadMin - thr90.leadMin} min.`;
    } else if (thr80?.leadMin != null && leadMin > thr80.leadMin) {
      comparisonNote = ` That beat the 80% threshold by ${leadMin - thr80.leadMin} min.`;
    }

    if (isCurrentlySaturated) {
      return {
        state: 'saturated',
        severity: 'critical',
        badgeLabel: 'Link saturated',
        heroPrefix: leadMin > 0 ? 'Warned early' : 'Actual lead time',
        heroValue: `${leadMin} min`,
        heroSuffix: leadMin > 0 ? 'before saturation' : 'at onset',
        detailLine:
          matchedForecast && leadMin > 0
            ? `Current ${formatPercent(latest.util)} · Forecast warned at ${formatUtcTime(matchedForecast.raised_at)} UTC before ${satStartStr} UTC saturation`
            : `Current ${formatPercent(latest.util)} (>= 95%) · No pre-saturation warning recorded before ${satStartStr} UTC`,
        soWhatSentence:
          leadMin > 0
            ? `The link is saturated at ${formatPercent(latest.util)}. Our forecast warned ${leadMin} minutes before the ${satStartStr} UTC crossing.${comparisonNote}${talkerClause}`
            : `The link reached ${formatPercent(latest.util)} at ${satStartStr} UTC with 0 min advance warning from forecast.${comparisonNote}${talkerClause}`,
        latestUtil: latest.util,
        latestBps: latest.bps,
        latestTime: latest.time,
        methodSummary,
      };
    }

    return {
      state: 'post_saturation',
      severity: leadMin > 0 ? 'ok' : 'warn',
      badgeLabel: leadMin > 0 ? 'Completed · Warned early' : 'Completed · Missed lead',
      heroPrefix: 'Actual lead time',
      heroValue: `${leadMin} min`,
      heroSuffix: leadMin > 0 ? 'before 95% saturation' : 'at saturation onset',
      detailLine:
        matchedForecast && leadMin > 0
          ? `Forecast warned at ${formatUtcTime(matchedForecast.raised_at)} UTC · Saturation started at ${satStartStr} UTC`
          : `Saturation started at ${satStartStr} UTC · No prior forecast warning before onset`,
      soWhatSentence:
        leadMin > 0
          ? `Our forecast warned ${leadMin} minutes ahead of the ${satStartStr} UTC saturation event.${comparisonNote}${talkerClause}`
          : `Forecast recorded 0 min lead ahead of the ${satStartStr} UTC saturation event.${comparisonNote}${talkerClause}`,
      latestUtil: latest.util,
      latestBps: latest.bps,
      latestTime: latest.time,
      methodSummary,
    };
  }

  // Case 2: Active pre-saturation warning or forecast crossing >= 95%
  const etaFromAlertMs = activeForecastAlert?.eta ? Date.parse(activeForecastAlert.eta) : null;
  const etaFromCurveMs = estimateForecastCrossingMs(forecastCurve, samples, satThreshold);
  const etaMs = etaFromAlertMs && Number.isFinite(etaFromAlertMs) ? etaFromAlertMs : etaFromCurveMs;

  if (etaMs !== null) {
    const minsRemaining = Math.max(0, Math.round((etaMs - latestMs) / 60_000));
    const etaStr = formatUtcTime(new Date(etaMs).toISOString());
    const warnedAtStr = activeForecastAlert
      ? `Warned at ${formatUtcTime(activeForecastAlert.raised_at)} UTC`
      : 'Projected from latest forecast curve';
    const thr90Alert = alerts.find((a) => a.method === 'thr90_1' && a.cleared_at === null);

    return {
      state: 'warning',
      severity: 'warn',
      badgeLabel: 'Saturation warning',
      heroPrefix: 'Link full in about',
      heroValue: minsRemaining === 0 ? '< 1 min' : `${minsRemaining} min`,
      heroSuffix: `ETA ${etaStr} UTC`,
      detailLine: `${warnedAtStr} · Current utilisation ${formatPercent(latest.util)} (${formatBps(latest.bps)})`,
      soWhatSentence: `Traffic is climbing toward 95% capacity (${etaStr} UTC projected).${
        thr90Alert
          ? ` The 90% static threshold also fired at ${formatUtcTime(thr90Alert.raised_at)} UTC.`
          : ' The 90% static threshold has not fired yet.'
      }${talkerClause}`,
      latestUtil: latest.util,
      latestBps: latest.bps,
      latestTime: latest.time,
      methodSummary,
    };
  }

  // Case 3: Normal traffic
  const maxPred =
    forecastCurve && forecastCurve.points.length > 0
      ? Math.max(...forecastCurve.points.map((p) => p.util_pred))
      : null;

  return {
    state: 'normal',
    severity: 'ok',
    badgeLabel: 'Normal traffic',
    heroPrefix: 'Current utilisation',
    heroValue: formatPercent(latest.util),
    heroSuffix: formatBps(latest.bps),
    detailLine:
      maxPred != null
        ? `${forecastHorizonMin ?? 60}-min forecast peak ${formatPercent(maxPred)} — below 95% threshold`
        : 'No saturation predicted within the forecast horizon',
    soWhatSentence: `Link utilisation (${formatPercent(latest.util)}) tracks below saturation with no crossing predicted ahead.${talkerClause}`,
    latestUtil: latest.util,
    latestBps: latest.bps,
    latestTime: latest.time,
    methodSummary,
  };
}

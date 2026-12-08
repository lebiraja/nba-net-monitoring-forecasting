import { useCallback, useEffect, useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import { AlertCircle, RefreshCw } from 'lucide-react';
import { ApiError, getEval } from '../api';
import { EChartBox } from '../components/EChartBox';
import {
  EmptyStatePanel,
  ErrorBanner,
  HonestyBadge,
  LoadingPanel,
} from '../components/StatusViews';
import type { EvalRow } from '../types';
import { formatMethodShort } from '../utils/format';

interface EvaluationScreenProps {
  onDbStatusChange: (ok: boolean) => void;
}

const SAT_METHODS = ['forecast', 'linear', 'thr80_1', 'thr80_5', 'thr90_1', 'thr90_5'] as const;
const FORECAST_METHODS = ['forecast', 'linear', 'persistence', 'profile'] as const;
const ANOMALY_METHODS_ORDER = ['robust_z', 'thr80_1', 'thr80_5', 'thr90_1', 'thr90_5'] as const;

interface ParsedEval {
  satAll: Record<string, Record<string, number>>;
  satRamp: Record<string, Record<string, number>>;
  satStep: Record<string, Record<string, number>>;
  maeAll: Record<string, Record<number, number>>;
  maeRamp: Record<string, Record<number, number>>;
  maeHorizons: number[];
  anomalyByScope: Record<string, Record<string, Record<string, number>>>;
  anomalyMethods: string[];
}

function parseEvalRows(rows: EvalRow[]): ParsedEval {
  const satAll: Record<string, Record<string, number>> = {};
  const satRamp: Record<string, Record<string, number>> = {};
  const satStep: Record<string, Record<string, number>> = {};
  const maeAll: Record<string, Record<number, number>> = {};
  const maeRamp: Record<string, Record<number, number>> = {};
  const horizonsSet = new Set<number>();
  const anomalyByScope: Record<string, Record<string, Record<string, number>>> = {};
  const anomalyMethodsSet = new Set<string>();

  for (const row of rows) {
    if (row.value == null || !Number.isFinite(row.value)) continue;
    const method = row.method;
    const scope = row.scope.toLowerCase();
    const metric = row.metric.toLowerCase();

    const horizonScopeMatch = scope.match(/^(ramp_)?h(\d+)$/);
    if (metric === 'mae_pp' && horizonScopeMatch) {
      const h = Number(horizonScopeMatch[2]);
      horizonsSet.add(h);
      const target = horizonScopeMatch[1] ? maeRamp : maeAll;
      target[method] = target[method] ?? {};
      target[method][h] = row.value;
      continue;
    }

    if (metric.startsWith('anomaly_')) {
      anomalyMethodsSet.add(method);
      anomalyByScope[scope] = anomalyByScope[scope] ?? {};
      anomalyByScope[scope][method] = anomalyByScope[scope][method] ?? {};
      anomalyByScope[scope][method][metric] = row.value;
      continue;
    }

    if (scope === 'step') {
      satStep[method] = satStep[method] ?? {};
      satStep[method][metric] = row.value;
    } else if (scope === 'ramp') {
      satRamp[method] = satRamp[method] ?? {};
      satRamp[method][metric] = row.value;
    } else if (scope === 'all') {
      satAll[method] = satAll[method] ?? {};
      satAll[method][metric] = row.value;
    }
  }

  const maeHorizons = Array.from(horizonsSet).sort((a, b) => a - b);
  const anomalyMethods = [
    ...ANOMALY_METHODS_ORDER.filter((m) => anomalyMethodsSet.has(m)),
    ...Array.from(anomalyMethodsSet).filter(
      (m) => !ANOMALY_METHODS_ORDER.includes(m as (typeof ANOMALY_METHODS_ORDER)[number]),
    ),
  ];

  return {
    satAll,
    satRamp,
    satStep,
    maeAll,
    maeRamp,
    maeHorizons,
    anomalyByScope,
    anomalyMethods,
  };
}

function fmtNum(val: number | undefined, suffix = '', decimals = 1): string {
  if (val == null || !Number.isFinite(val)) return '—';
  return `${val.toFixed(decimals)}${suffix}`;
}

function fmtDetected(sc: Record<string, number> | undefined): string {
  if (!sc || sc.events_total == null) return '—';
  const det = sc.events_detected ?? 0;
  const tot = sc.events_total;
  const warned = sc.events_warned_before_onset;
  return warned != null
    ? `${det.toFixed(0)}/${tot.toFixed(0)} (${warned.toFixed(0)} pre)`
    : `${det.toFixed(0)}/${tot.toFixed(0)}`;
}

function bestMethods(
  items: Array<{ method: string; value: number | undefined }>,
  mode: 'max' | 'min',
): { value: number; methods: string[] } | null {
  const valid = items.filter((x): x is { method: string; value: number } => x.value != null && Number.isFinite(x.value));
  if (valid.length === 0) return null;
  const bestVal =
    mode === 'max'
      ? Math.max(...valid.map((x) => x.value))
      : Math.min(...valid.map((x) => x.value));
  const tol = 1e-6;
  const methods = valid.filter((x) => Math.abs(x.value - bestVal) <= tol).map((x) => x.method);
  return { value: bestVal, methods };
}

function joinMethodNames(methods: string[]): string {
  return methods.map((m) => (m === 'forecast' ? 'forecast' : formatMethodShort(m))).join(', ');
}

export function EvaluationScreen({ onDbStatusChange }: EvaluationScreenProps) {
  const [rows, setRows] = useState<EvalRow[]>([]);
  const [maeScope, setMaeScope] = useState<'all' | 'ramp'>('all');
  const [initialLoading, setInitialLoading] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fetchEval = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const res = await getEval(signal);
        onDbStatusChange(true);
        setErrorMsg(null);
        setRows(res.rows);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof ApiError && err.status === 503) {
          onDbStatusChange(false);
          setErrorMsg('Database is unavailable. Verify timescaledb is running.');
        } else {
          setErrorMsg(err instanceof Error ? err.message : 'Unable to load evaluation results.');
        }
      } finally {
        setInitialLoading(false);
      }
    },
    [onDbStatusChange],
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchEval(controller.signal);
    return () => controller.abort();
  }, [fetchEval]);

  const parsed = useMemo(() => parseEvalRows(rows), [rows]);

  const activeSatMethods = useMemo(
    () => SAT_METHODS.filter((m) => parsed.satRamp[m] || parsed.satStep[m] || parsed.satAll[m]),
    [parsed],
  );
  const activeForecastMethods = useMemo(
    () => FORECAST_METHODS.filter((m) => parsed.maeAll[m] || parsed.maeRamp[m]),
    [parsed],
  );
  const displayHorizons = useMemo(
    () => (parsed.maeHorizons.length > 0 ? parsed.maeHorizons : [15, 30, 60]),
    [parsed.maeHorizons],
  );

  const leadChartOption = useMemo<EChartsOption>(() => {
    const methods = activeSatMethods.length > 0 ? activeSatMethods : SAT_METHODS;
    return {
      animation: false,
      grid: { left: 48, right: 20, top: 40, bottom: 38 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: '#ffffff',
        borderColor: '#cbd5e1',
        textStyle: { color: '#0f172a', fontSize: 13 },
      },
      legend: {
        top: 4,
        textStyle: { color: '#334155', fontSize: 13 },
      },
      xAxis: {
        type: 'category',
        data: methods.map((m) => (m === 'forecast' ? 'Forecast' : formatMethodShort(m))),
        axisLabel: { color: '#334155', fontSize: 13, interval: 0 },
        axisLine: { lineStyle: { color: '#cbd5e1' } },
      },
      yAxis: {
        type: 'value',
        name: 'min',
        nameTextStyle: { color: '#475569', fontSize: 13 },
        axisLabel: { color: '#475569', fontSize: 13 },
        splitLine: { lineStyle: { color: '#e2e8f0' } },
      },
      series: [
        {
          name: 'Ramp median lead (min)',
          type: 'bar',
          barMaxWidth: 28,
          itemStyle: { color: '#0f766e', borderRadius: [3, 3, 0, 0] },
          label: {
            show: true,
            position: 'top',
            fontSize: 13,
            color: '#0f172a',
            formatter: (p) => `${Number(p.value ?? 0).toFixed(1)}m`,
          },
          data: methods.map((m) => parsed.satRamp[m]?.median_lead_min ?? 0),
        },
        {
          name: 'Step median lead (min)',
          type: 'bar',
          barMaxWidth: 28,
          itemStyle: {
            color: '#94a3b8',
            borderColor: '#475569',
            borderWidth: 1,
            borderRadius: [3, 3, 0, 0],
          },
          label: {
            show: true,
            position: 'top',
            fontSize: 13,
            color: '#475569',
            formatter: (p) => `${Number(p.value ?? 0).toFixed(1)}m`,
          },
          data: methods.map((m) => parsed.satStep[m]?.median_lead_min ?? 0),
        },
      ],
    };
  }, [activeSatMethods, parsed]);

  const falseAlarmChartOption = useMemo<EChartsOption>(() => {
    const methods = activeSatMethods.length > 0 ? activeSatMethods : SAT_METHODS;
    return {
      animation: false,
      grid: { left: 48, right: 20, top: 40, bottom: 38 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: '#ffffff',
        borderColor: '#cbd5e1',
        textStyle: { color: '#0f172a', fontSize: 13 },
      },
      legend: {
        top: 4,
        textStyle: { color: '#334155', fontSize: 13 },
      },
      xAxis: {
        type: 'category',
        data: methods.map((m) => (m === 'forecast' ? 'Forecast' : formatMethodShort(m))),
        axisLabel: { color: '#334155', fontSize: 13, interval: 0 },
        axisLine: { lineStyle: { color: '#cbd5e1' } },
      },
      yAxis: {
        type: 'value',
        axisLabel: { color: '#475569', fontSize: 13 },
        splitLine: { lineStyle: { color: '#e2e8f0' } },
      },
      series: [
        {
          name: 'False episodes / day',
          type: 'bar',
          barMaxWidth: 28,
          itemStyle: { color: '#d97706', borderRadius: [3, 3, 0, 0] },
          label: {
            show: true,
            position: 'top',
            fontSize: 13,
            color: '#92400e',
            formatter: (p) => Number(p.value ?? 0).toFixed(2),
          },
          data: methods.map((m) => parsed.satAll[m]?.false_episodes_per_day ?? 0),
        },
        {
          name: 'False alarm min / day',
          type: 'bar',
          barMaxWidth: 28,
          itemStyle: { color: '#64748b', borderRadius: [3, 3, 0, 0] },
          label: {
            show: true,
            position: 'top',
            fontSize: 13,
            color: '#334155',
            formatter: (p) => Number(p.value ?? 0).toFixed(1),
          },
          data: methods.map((m) => parsed.satAll[m]?.false_alarm_min_per_day ?? 0),
        },
      ],
    };
  }, [activeSatMethods, parsed]);

  const maeChartOption = useMemo<EChartsOption>(() => {
    const source = maeScope === 'ramp' ? parsed.maeRamp : parsed.maeAll;
    const methods = activeForecastMethods.length > 0 ? activeForecastMethods : FORECAST_METHODS;
    const palette: Record<string, string> = {
      forecast: '#0f766e',
      linear: '#475569',
      persistence: '#d97706',
      profile: '#94a3b8',
    };
    return {
      animation: false,
      grid: { left: 52, right: 20, top: 40, bottom: 38 },
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        backgroundColor: '#ffffff',
        borderColor: '#cbd5e1',
        textStyle: { color: '#0f172a', fontSize: 13 },
      },
      legend: {
        top: 4,
        textStyle: { color: '#334155', fontSize: 13 },
      },
      xAxis: {
        type: 'category',
        data: displayHorizons.map((h) => `${h} min ahead`),
        axisLabel: { color: '#334155', fontSize: 13 },
        axisLine: { lineStyle: { color: '#cbd5e1' } },
      },
      yAxis: {
        type: 'value',
        name: 'MAE (pp)',
        nameTextStyle: { color: '#475569', fontSize: 13 },
        axisLabel: { color: '#475569', fontSize: 13 },
        splitLine: { lineStyle: { color: '#e2e8f0' } },
      },
      series: methods.map((m) => ({
        name: formatMethodShort(m),
        type: 'bar',
        barMaxWidth: 26,
        itemStyle: { color: palette[m] ?? '#475569', borderRadius: [3, 3, 0, 0] },
        label: {
          show: true,
          position: 'top',
          fontSize: 13,
          color: '#0f172a',
          formatter: (p: { value?: unknown }) => Number(p.value ?? 0).toFixed(1),
        },
        data: displayHorizons.map((h) => source[m]?.[h] ?? 0),
      })),
    };
  }, [maeScope, activeForecastMethods, displayHorizons, parsed]);

  const satMethodsList = activeSatMethods.length > 0 ? activeSatMethods : [...SAT_METHODS];
  const fcMethodsList = activeForecastMethods.length > 0 ? activeForecastMethods : [...FORECAST_METHODS];

  const derived = useMemo(() => {
    const forecastRampLead = parsed.satRamp.forecast?.median_lead_min;
    const forecastStepLead = parsed.satStep.forecast?.median_lead_min;
    const forecastFalseEp = parsed.satAll.forecast?.false_episodes_per_day;
    const forecastFalseMin = parsed.satAll.forecast?.false_alarm_min_per_day;
    const forecastPrec = parsed.satAll.forecast?.precision;

    const bestRampLead = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satRamp[m]?.median_lead_min })),
      'max',
    );
    const bestStepLead = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satStep[m]?.median_lead_min })),
      'max',
    );
    const lowestFalseEp = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satAll[m]?.false_episodes_per_day })),
      'min',
    );
    const highestFalseEp = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satAll[m]?.false_episodes_per_day })),
      'max',
    );
    const lowestFalseMin = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satAll[m]?.false_alarm_min_per_day })),
      'min',
    );
    const bestPrecision = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satAll[m]?.precision })),
      'max',
    );

    const thr80False = parsed.satAll.thr80_1?.false_episodes_per_day;

    // Benchmark summary sentence derived strictly from API rows
    const summaryParts: string[] = [];
    if (forecastRampLead != null) {
      let rampCmp = '';
      if (bestRampLead && !bestRampLead.methods.includes('forecast')) {
        rampCmp = ` (behind ${joinMethodNames(bestRampLead.methods)} at ${bestRampLead.value.toFixed(1)} min)`;
      } else if (bestRampLead && bestRampLead.methods.includes('forecast')) {
        const runners = satMethodsList
          .filter((m) => m !== 'forecast' && parsed.satRamp[m]?.median_lead_min != null)
          .sort((a, b) => (parsed.satRamp[b].median_lead_min ?? 0) - (parsed.satRamp[a].median_lead_min ?? 0));
        if (runners.length > 0) {
          rampCmp = ` (ahead of ${formatMethodShort(runners[0])} at ${parsed.satRamp[runners[0]].median_lead_min.toFixed(1)} min)`;
        }
      }
      summaryParts.push(
        `On gradual saturation ramps, forecast warns a median ${forecastRampLead.toFixed(1)} min before the 95% crossing${rampCmp}`,
      );
    } else {
      summaryParts.push('Measured saturation warning and forecast metrics from eval_results');
    }

    if (forecastFalseEp != null && forecastPrec != null) {
      let falseClause = `, with ${forecastFalseEp.toFixed(2)} false episodes/day (${(forecastPrec * 100).toFixed(1)}% precision)`;
      if (thr80False != null) {
        falseClause += ` compared to ${thr80False.toFixed(2)} false episodes/day for thr80_1`;
      }
      summaryParts.push(falseClause);
    }
    if (forecastStepLead != null) {
      const stepSuffix =
        bestStepLead && !bestStepLead.methods.includes('forecast') && bestStepLead.value > forecastStepLead
          ? ` (trailing ${joinMethodNames(bestStepLead.methods)} at ${bestStepLead.value.toFixed(1)} min)`
          : '';
      summaryParts.push(
        `. On sudden step jumps, forecast median lead is ${forecastStepLead.toFixed(1)} min${stepSuffix}.`,
      );
    } else {
      summaryParts.push('.');
    }
    const benchmarkSummary = summaryParts.join('');

    // Lead time chart reading
    let leadReading = 'No saturation lead-time rows found.';
    if (bestRampLead) {
      const rampLeaderText = bestRampLead.methods.includes('forecast')
        ? `forecast matches or leads all methods on ramps (${bestRampLead.value.toFixed(1)} min median)`
        : `${joinMethodNames(bestRampLead.methods)} achieves the longest ramp median lead (${bestRampLead.value.toFixed(1)} min vs ${fmtNum(forecastRampLead, ' min')} for forecast)`;
      const stepLeaderText = bestStepLead
        ? bestStepLead.value <= 0
          ? 'all tested methods drop to 0.0 min median lead on sudden steps'
          : `${joinMethodNames(bestStepLead.methods)} reaches ${bestStepLead.value.toFixed(1)} min on steps vs ${fmtNum(forecastStepLead, ' min')} for forecast`
        : '';
      leadReading = stepLeaderText ? `${rampLeaderText}; ${stepLeaderText}.` : `${rampLeaderText}.`;
    }

    // False alarm chart reading
    let falseReading = 'No false-alarm rows found.';
    if (lowestFalseEp && highestFalseEp) {
      const forecastNote =
        forecastFalseEp != null
          ? lowestFalseEp.methods.includes('forecast')
            ? ` forecast matches the lowest rate at ${forecastFalseEp.toFixed(2)} false ep/day.`
            : ` forecast records ${forecastFalseEp.toFixed(2)} false ep/day (${fmtNum(forecastFalseMin, ' min/day')}).`
          : '';
      falseReading = `${joinMethodNames(lowestFalseEp.methods)} has the fewest false episodes (${lowestFalseEp.value.toFixed(2)}/day), while ${joinMethodNames(highestFalseEp.methods)} fires most often (${highestFalseEp.value.toFixed(2)}/day).${forecastNote}`;
    }

    // MAE chart reading (for active maeScope)
    const activeMae = maeScope === 'ramp' ? parsed.maeRamp : parsed.maeAll;
    const longestH = displayHorizons[displayHorizons.length - 1];
    const bestLongestMae = bestMethods(
      fcMethodsList.map((m) => ({ method: m, value: activeMae[m]?.[longestH] })),
      'min',
    );
    const forecastLongestMae = activeMae.forecast?.[longestH];
    let maeReading = 'No forecast error rows found for this scope.';
    if (bestLongestMae) {
      const scopeLabel = maeScope === 'ramp' ? 'inside ramps' : 'across all samples';
      if (bestLongestMae.methods.includes('forecast')) {
        const others = fcMethodsList
          .filter((m) => m !== 'forecast' && activeMae[m]?.[longestH] != null)
          .sort((a, b) => activeMae[a][longestH] - activeMae[b][longestH]);
        const runner =
          others.length > 0
            ? ` (next best: ${formatMethodShort(others[0])} at ${activeMae[others[0]][longestH].toFixed(1)} pp)`
            : '';
        maeReading = `At ${longestH} min ${scopeLabel}, forecast has the lowest error at ${bestLongestMae.value.toFixed(1)} pp${runner}.`;
      } else {
        maeReading = `At ${longestH} min ${scopeLabel}, ${joinMethodNames(bestLongestMae.methods)} has lower error (${bestLongestMae.value.toFixed(1)} pp) than forecast (${fmtNum(forecastLongestMae, ' pp')}).`;
      }
    }

    // Dynamically compute every metric where our method loses (forecast or robust_z)
    const losses: Array<{ title: string; text: string }> = [];

    if (
      forecastStepLead != null &&
      bestStepLead &&
      !bestStepLead.methods.includes('forecast') &&
      bestStepLead.value > forecastStepLead
    ) {
      losses.push({
        title: 'Sudden step jumps',
        text: `forecast achieves ${forecastStepLead.toFixed(1)} min median lead on steps vs ${bestStepLead.value.toFixed(1)} min for ${joinMethodNames(bestStepLead.methods)}.`,
      });
    } else if (forecastStepLead != null && forecastStepLead <= 0) {
      const forecastPreStep = parsed.satStep.forecast?.events_warned_before_onset ?? 0;
      const stepTotal = parsed.satStep.forecast?.events_total ?? 0;
      const preStepLeader = bestMethods(
        satMethodsList.map((m) => ({ method: m, value: parsed.satStep[m]?.events_warned_before_onset })),
        'max',
      );
      if (preStepLeader && !preStepLeader.methods.includes('forecast') && preStepLeader.value > forecastPreStep) {
        losses.push({
          title: 'Sudden step jumps',
          text: `forecast warned before onset on ${forecastPreStep.toFixed(0)}/${stepTotal.toFixed(0)} steps (median ${forecastStepLead.toFixed(1)} min), behind ${joinMethodNames(preStepLeader.methods)} (${preStepLeader.value.toFixed(0)}/${stepTotal.toFixed(0)}).`,
        });
      } else {
        losses.push({
          title: 'Sudden step jumps',
          text: `forecast median lead drops to ${forecastStepLead.toFixed(1)} min (${forecastPreStep.toFixed(0)}/${stepTotal.toFixed(0)} warned before onset) because a jump cannot be predicted before confirmation.`,
        });
      }
    }

    if (
      forecastRampLead != null &&
      bestRampLead &&
      !bestRampLead.methods.includes('forecast') &&
      bestRampLead.value > forecastRampLead
    ) {
      losses.push({
        title: 'Ramp median lead time',
        text: `forecast warns a median ${forecastRampLead.toFixed(1)} min ahead on ramps vs ${bestRampLead.value.toFixed(1)} min for ${joinMethodNames(bestRampLead.methods)}.`,
      });
    }

    const rampWarnedForecast = parsed.satRamp.forecast?.events_warned_before_onset;
    const rampTotal = parsed.satRamp.forecast?.events_total;
    const bestRampWarned = bestMethods(
      satMethodsList.map((m) => ({ method: m, value: parsed.satRamp[m]?.events_warned_before_onset })),
      'max',
    );
    if (
      rampWarnedForecast != null &&
      rampTotal != null &&
      bestRampWarned &&
      !bestRampWarned.methods.includes('forecast') &&
      bestRampWarned.value > rampWarnedForecast
    ) {
      losses.push({
        title: 'Ramp pre-onset recall',
        text: `forecast warned before onset on ${rampWarnedForecast.toFixed(0)}/${rampTotal.toFixed(0)} ramps vs ${bestRampWarned.value.toFixed(0)}/${rampTotal.toFixed(0)} for ${joinMethodNames(bestRampWarned.methods)}.`,
      });
    }

    if (
      forecastFalseEp != null &&
      lowestFalseEp &&
      !lowestFalseEp.methods.includes('forecast') &&
      lowestFalseEp.value < forecastFalseEp
    ) {
      losses.push({
        title: 'False episodes per day',
        text: `forecast records ${forecastFalseEp.toFixed(2)} false episodes/day vs ${lowestFalseEp.value.toFixed(2)} for ${joinMethodNames(lowestFalseEp.methods)}.`,
      });
    }

    if (
      forecastFalseMin != null &&
      lowestFalseMin &&
      !lowestFalseMin.methods.includes('forecast') &&
      lowestFalseMin.value < forecastFalseMin
    ) {
      losses.push({
        title: 'False alarm minutes per day',
        text: `forecast spends ${forecastFalseMin.toFixed(1)} min/day in false alarms vs ${lowestFalseMin.value.toFixed(1)} min/day for ${joinMethodNames(lowestFalseMin.methods)}.`,
      });
    }

    if (
      forecastPrec != null &&
      bestPrecision &&
      !bestPrecision.methods.includes('forecast') &&
      bestPrecision.value > forecastPrec
    ) {
      losses.push({
        title: 'Precision',
        text: `forecast achieves ${(forecastPrec * 100).toFixed(1)}% precision vs ${(bestPrecision.value * 100).toFixed(1)}% for ${joinMethodNames(bestPrecision.methods)}.`,
      });
    }

    const maeLosses: string[] = [];
    for (const [label, tbl] of [
      ['all samples', parsed.maeAll],
      ['inside ramps', parsed.maeRamp],
    ] as const) {
      for (const h of displayHorizons) {
        const fVal = tbl.forecast?.[h];
        const bestH = bestMethods(
          fcMethodsList.map((m) => ({ method: m, value: tbl[m]?.[h] })),
          'min',
        );
        if (fVal != null && bestH && !bestH.methods.includes('forecast') && bestH.value < fVal) {
          maeLosses.push(
            `${label} h${h}: forecast ${fVal.toFixed(1)} pp vs ${joinMethodNames(bestH.methods)} ${bestH.value.toFixed(1)} pp`,
          );
        }
      }
    }
    if (maeLosses.length > 0) {
      losses.push({
        title: 'Forecast MAE horizons',
        text: `Lower error achieved by a baseline at ${maeLosses.join('; ')}.`,
      });
    }

    const anomAll = parsed.anomalyByScope.all ?? {};
    const rzDelay = anomAll.robust_z?.anomaly_median_delay_min;
    const bestAnomDelay = bestMethods(
      parsed.anomalyMethods.map((m) => ({ method: m, value: anomAll[m]?.anomaly_median_delay_min })),
      'min',
    );
    if (
      rzDelay != null &&
      bestAnomDelay &&
      !bestAnomDelay.methods.includes('robust_z') &&
      bestAnomDelay.value < rzDelay
    ) {
      losses.push({
        title: 'Anomaly delay (overall)',
        text: `robust_z median delay is ${rzDelay.toFixed(1)} min vs ${bestAnomDelay.value.toFixed(1)} min for ${joinMethodNames(bestAnomDelay.methods)}.`,
      });
    }
    const rzFalse = anomAll.robust_z?.anomaly_false_episodes_per_day;
    const bestAnomFalse = bestMethods(
      parsed.anomalyMethods.map((m) => ({ method: m, value: anomAll[m]?.anomaly_false_episodes_per_day })),
      'min',
    );
    if (
      rzFalse != null &&
      bestAnomFalse &&
      !bestAnomFalse.methods.includes('robust_z') &&
      bestAnomFalse.value < rzFalse
    ) {
      losses.push({
        title: 'Anomaly false episodes',
        text: `robust_z logs ${rzFalse.toFixed(2)} false episodes/day vs ${bestAnomFalse.value.toFixed(2)} for ${joinMethodNames(bestAnomFalse.methods)}.`,
      });
    }

    // Anomaly one-line summary derived from API rows
    let anomalyReading = 'No anomaly summary rows available.';
    const rzAll = anomAll.robust_z;
    if (rzAll) {
      const rzRate = rzAll.anomaly_detection_rate;
      const offRate = parsed.anomalyByScope.offhours?.robust_z?.anomaly_detection_rate;
      const dropRate = parsed.anomalyByScope.drop?.robust_z?.anomaly_detection_rate;
      const bestThresholdAll = bestMethods(
        parsed.anomalyMethods
          .filter((m) => m !== 'robust_z')
          .map((m) => ({ method: m, value: anomAll[m]?.anomaly_detection_rate })),
        'max',
      );
      const parts: string[] = [];
      if (rzRate != null) {
        parts.push(`robust_z detects ${(rzRate * 100).toFixed(0)}% of labelled anomalies overall`);
      }
      if (offRate != null && dropRate != null) {
        parts.push(
          `(${(offRate * 100).toFixed(0)}% of off-hours spikes, ${(dropRate * 100).toFixed(0)}% of drops)`,
        );
      }
      if (bestThresholdAll) {
        parts.push(
          `vs up to ${(bestThresholdAll.value * 100).toFixed(0)}% for ${joinMethodNames(bestThresholdAll.methods)}`,
        );
      }
      if (rzFalse != null) {
        parts.push(`at ${rzFalse.toFixed(2)} false ep/day`);
      }
      anomalyReading = `${parts.join(' ')}.`;
    }

    return {
      bestRampLead,
      bestStepLead,
      lowestFalseEp,
      bestPrecision,
      benchmarkSummary,
      leadReading,
      falseReading,
      maeReading,
      losses,
      anomalyReading,
    };
  }, [parsed, satMethodsList, fcMethodsList, maeScope, displayHorizons]);

  const describeSatRow = (m: string): string => {
    const ramp = parsed.satRamp[m] ?? {};
    const step = parsed.satStep[m] ?? {};
    const all = parsed.satAll[m] ?? {};
    const parts: string[] = [];
    if (ramp.median_lead_min != null) {
      const rankTag = derived.bestRampLead?.methods.includes(m) ? ' (highest ramp lead)' : '';
      parts.push(`Ramp median ${ramp.median_lead_min.toFixed(1)}m${rankTag}`);
    }
    if (step.median_lead_min != null) {
      parts.push(`step ${step.median_lead_min.toFixed(1)}m`);
    }
    if (all.false_episodes_per_day != null) {
      const precText = all.precision != null ? `, ${(all.precision * 100).toFixed(0)}% precision` : '';
      parts.push(`${all.false_episodes_per_day.toFixed(2)} false ep/day${precText}`);
    }
    return parts.length > 0 ? `${parts.join('; ')}.` : 'No metrics available.';
  };

  return (
    <div className="space-y-4">
      <section className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-slate-200 bg-white px-4 py-3 sm:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <HonestyBadge
            label="Offline evaluation · Generated synthetic benchmark"
            tone="synthetic"
          />
          <span className="text-[14px] text-slate-700">
            Measured on unseen test seeds (no tuning on test data)
          </span>
        </div>
        <button
          type="button"
          onClick={() => void fetchEval()}
          className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-[13px] font-medium text-slate-800 transition-colors duration-150 hover:bg-slate-100"
        >
          <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
          Refresh
        </button>
      </section>

      {errorMsg && (
        <ErrorBanner
          title="Evaluation data unavailable"
          detail={errorMsg}
          onRetry={() => void fetchEval()}
        />
      )}

      {initialLoading ? (
        <LoadingPanel label="Loading evaluation metrics..." />
      ) : rows.length === 0 ? (
        <EmptyStatePanel
          title="No evaluation metrics stored in eval_results yet"
          description="Run the offline evaluator with --to-db on generated test datasets to populate lead time, false-alarm, and forecast error comparisons."
          commands={[
            'docker compose run --rm sim python -m netmon.analytics.evaluate --data fixtures/tiny --out data/results-tiny --to-db',
          ]}
        />
      ) : (
        <>
          {/* Plain-English "So what" takeaway */}
          <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
            <h2 className="text-[15px] font-semibold text-slate-900">
              Benchmark summary (generated synthetic weeks)
            </h2>
            <p className="mt-2 text-[16px] leading-relaxed text-slate-800">
              {derived.benchmarkSummary}
            </p>
          </section>

          {/* Row 1: Lead time + False alarms */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
              <h3 className="text-[16px] font-semibold text-slate-900">
                Saturation warning lead time: ramp vs. step
              </h3>
              <EChartBox
                option={leadChartOption}
                className="mt-2 h-[270px] w-full"
                ariaLabel="Median warning lead time comparison across methods for ramp and step events"
              />
              <p className="mt-2 border-t border-slate-100 pt-2 text-[13px] text-slate-700">
                Reading: {derived.leadReading}
              </p>
            </section>

            <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
              <h3 className="text-[16px] font-semibold text-slate-900">
                False alarm burden (lower is better)
              </h3>
              <EChartBox
                option={falseAlarmChartOption}
                className="mt-2 h-[270px] w-full"
                ariaLabel="False episodes per day and false alarm minutes per day by method"
              />
              <p className="mt-2 border-t border-slate-100 pt-2 text-[13px] text-slate-700">
                Reading: {derived.falseReading}
              </p>
            </section>
          </div>

          {/* Row 2: Forecast MAE + Honest Where we lose */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6 lg:col-span-7">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-[16px] font-semibold text-slate-900">
                  Forecast error (MAE in percentage points of capacity)
                </h3>
                <div className="inline-flex rounded-md border border-slate-300 bg-slate-50 p-0.5 text-[13px]">
                  <button
                    type="button"
                    onClick={() => setMaeScope('all')}
                    className={`rounded px-2.5 py-1 font-medium transition-colors duration-150 ${
                      maeScope === 'all'
                        ? 'bg-teal-700 text-white'
                        : 'text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    All samples
                  </button>
                  <button
                    type="button"
                    onClick={() => setMaeScope('ramp')}
                    className={`rounded px-2.5 py-1 font-medium transition-colors duration-150 ${
                      maeScope === 'ramp'
                        ? 'bg-teal-700 text-white'
                        : 'text-slate-700 hover:bg-slate-200'
                    }`}
                  >
                    Inside ramps
                  </button>
                </div>
              </div>
              <EChartBox
                option={maeChartOption}
                className="mt-2 h-[260px] w-full"
                ariaLabel="Forecast mean absolute error across horizons"
              />
              <p className="mt-2 border-t border-slate-100 pt-2 text-[13px] text-slate-700">
                Reading: {derived.maeReading}
              </p>
            </section>

            <section
              aria-label="Where our method loses"
              className="flex flex-col justify-between rounded-lg border border-amber-200 bg-amber-50/40 p-4 sm:p-6 lg:col-span-5"
            >
              <div className="space-y-3">
                <div className="flex items-center gap-2 text-amber-900">
                  <AlertCircle className="h-5 w-5 shrink-0 text-amber-700" aria-hidden="true" />
                  <h3 className="text-[16px] font-semibold">Where our method loses</h3>
                </div>
                <ul className="space-y-2 text-[14px] leading-relaxed text-slate-800">
                  {derived.losses.length === 0 ? (
                    <li>
                      No measured deficit found across the loaded rows; check step and MAE horizons
                      for trade-offs.
                    </li>
                  ) : (
                    derived.losses.map((item) => (
                      <li key={item.title}>
                        <strong className="font-semibold text-slate-900">{item.title}:</strong>{' '}
                        {item.text}
                      </li>
                    ))
                  )}
                </ul>
              </div>
              <p className="mt-4 border-t border-amber-200/80 pt-3 text-[13px] text-amber-950">
                All figures above are measured on generated synthetic traffic; they are not claims
                about production campus links.
              </p>
            </section>
          </div>

          {/* Full Comparison Table */}
          <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
            <h3 className="text-[16px] font-semibold text-slate-900">
              Full saturation warning comparison
            </h3>
            <p className="text-[13px] text-slate-600">
              Pooled across synthetic evaluation seeds; plain reading derived directly from measured metrics
            </p>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-600">
                    <th scope="col" className="py-2 pr-3 font-medium">
                      Method
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Ramps det / pre
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Ramp lead (med / p25)
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Step lead (med)
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Precision
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      False ep / day
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      False min / day
                    </th>
                    <th scope="col" className="py-2 pl-2 font-medium">
                      Reading
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {satMethodsList.map((m) => {
                    const ramp = parsed.satRamp[m] ?? {};
                    const step = parsed.satStep[m] ?? {};
                    const all = parsed.satAll[m] ?? {};
                    const isOurs = m === 'forecast';

                    return (
                      <tr key={m} className={isOurs ? 'bg-teal-50/50' : undefined}>
                        <td className="py-2.5 pr-3 font-mono font-medium text-slate-900">
                          {m}
                          {isOurs && (
                            <span className="ml-2 rounded border border-teal-200 bg-teal-50 px-1.5 py-0.5 font-sans text-[13px] font-medium text-teal-900">
                              Ours
                            </span>
                          )}
                        </td>
                        <td className="whitespace-nowrap py-2.5 pr-3 text-right font-mono tabular-nums text-slate-800">
                          {fmtDetected(ramp)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono tabular-nums text-slate-900">
                          {fmtNum(ramp.median_lead_min, 'm', 1)} / {fmtNum(ramp.p25_lead_min, 'm', 1)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono tabular-nums text-slate-700">
                          {fmtNum(step.median_lead_min, 'm', 1)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono tabular-nums text-slate-900">
                          {all.precision != null ? `${(all.precision * 100).toFixed(1)}%` : '—'}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono tabular-nums text-slate-900">
                          {fmtNum(all.false_episodes_per_day, '', 2)}
                        </td>
                        <td className="py-2.5 pr-3 text-right font-mono tabular-nums text-slate-700">
                          {fmtNum(all.false_alarm_min_per_day, 'm', 1)}
                        </td>
                        <td className="py-2.5 pl-2 text-slate-700">{describeSatRow(m)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Anomaly detection metrics if present */}
          {parsed.anomalyMethods.length > 0 && (
            <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
              <h3 className="text-[16px] font-semibold text-slate-900">
                Anomaly detection comparison (off-hours, drops, ramps &amp; steps)
              </h3>
              <p className="text-[13px] text-slate-600">{derived.anomalyReading}</p>
              <div className="mt-3 overflow-x-auto">
                <table className="w-full border-collapse text-left text-[13px]">
                  <thead>
                    <tr className="border-b border-slate-200 text-slate-600">
                      <th scope="col" className="py-2 pr-3 font-medium">
                        Method
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        All anomalies
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        Off-hours
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        Drops
                      </th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">
                        Median delay
                      </th>
                      <th scope="col" className="py-2 text-right font-medium">
                        False episodes / day
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {parsed.anomalyMethods.map((m) => {
                      const allRow = parsed.anomalyByScope.all?.[m] ?? {};
                      const offRow = parsed.anomalyByScope.offhours?.[m] ?? {};
                      const dropRow = parsed.anomalyByScope.drop?.[m] ?? {};
                      return (
                        <tr key={m} className={m === 'robust_z' ? 'bg-teal-50/50' : undefined}>
                          <td className="py-2 pr-3 font-mono font-medium text-slate-900">{m}</td>
                          <td className="py-2 pr-3 text-right font-mono tabular-nums text-slate-900">
                            {allRow.anomaly_detection_rate != null
                              ? `${(allRow.anomaly_detection_rate * 100).toFixed(0)}%`
                              : '—'}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono tabular-nums text-slate-800">
                            {offRow.anomaly_detection_rate != null
                              ? `${(offRow.anomaly_detection_rate * 100).toFixed(0)}%`
                              : '—'}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono tabular-nums text-slate-800">
                            {dropRow.anomaly_detection_rate != null
                              ? `${(dropRow.anomaly_detection_rate * 100).toFixed(0)}%`
                              : '—'}
                          </td>
                          <td className="py-2 pr-3 text-right font-mono tabular-nums text-slate-800">
                            {fmtNum(allRow.anomaly_median_delay_min, ' min', 1)}
                          </td>
                          <td className="py-2 text-right font-mono tabular-nums text-slate-800">
                            {fmtNum(allRow.anomaly_false_episodes_per_day, '', 2)}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}

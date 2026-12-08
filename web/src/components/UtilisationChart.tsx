import { useMemo, useState } from 'react';
import type { EChartsOption } from 'echarts';
import type { AlertRecord, LabelInterval, SeriesResponse } from '../types';
import {
  METHOD_VISUALS,
  formatBps,
  formatKindLabel,
  formatMethodShort,
  formatPercent,
  formatUtcTime,
} from '../utils/format';
import { EChartBox } from './EChartBox';

interface UtilisationChartProps {
  series: SeriesResponse;
  alerts: AlertRecord[];
  highlightedMethod: string | null;
  showGroundTruthDefault?: boolean;
}

const LABEL_COLORS: Record<string, { bg: string; text: string }> = {
  saturation: { bg: 'rgba(220, 38, 38, 0.10)', text: '#991b1b' },
  ramp: { bg: 'rgba(217, 119, 6, 0.08)', text: '#92400e' },
  step: { bg: 'rgba(220, 38, 38, 0.08)', text: '#991b1b' },
  benign_ramp: { bg: 'rgba(100, 116, 139, 0.09)', text: '#475569' },
  benign_burst: { bg: 'rgba(100, 116, 139, 0.09)', text: '#475569' },
  drop: { bg: 'rgba(15, 118, 110, 0.08)', text: '#115e59' },
  offhours: { bg: 'rgba(15, 118, 110, 0.08)', text: '#115e59' },
};

function findAnchorUtil(
  samples: SeriesResponse['samples'],
  madeAtMs: number,
): number | null {
  if (samples.length === 0) return null;
  let chosen = samples[0].util;
  for (const s of samples) {
    const t = Date.parse(s.time);
    if (t <= madeAtMs) {
      chosen = s.util;
    } else {
      break;
    }
  }
  return chosen;
}

export function UtilisationChart({
  series,
  alerts,
  highlightedMethod,
  showGroundTruthDefault = true,
}: UtilisationChartProps) {
  const [showLinear, setShowLinear] = useState(true);
  const [showThresholds, setShowThresholds] = useState(true);
  const [showLabels, setShowLabels] = useState(showGroundTruthDefault);

  const hasLinearForecast = Boolean(series.forecasts.linear?.points?.length);
  const hasLabels = series.labels.length > 0;

  const option = useMemo<EChartsOption>(() => {
    const observedData: [number, number, number][] = series.samples.map((s) => [
      Date.parse(s.time),
      s.util,
      s.bps,
    ]);

    const fcCurve = series.forecasts.forecast;
    const linCurve = series.forecasts.linear;

    let minTs = observedData.length > 0 ? observedData[0][0] : Date.now();
    let maxTs = observedData.length > 0 ? observedData[observedData.length - 1][0] : minTs + 3600_000;

    const forecastLineData: [number, number][] = [];
    const forecastBandLow: [number, number][] = [];
    const forecastBandHigh: [number, number][] = [];
    const bandTuples: [number, number, number][] = [];

    if (fcCurve && fcCurve.points.length > 0) {
      const madeAtMs = Date.parse(fcCurve.made_at);
      const anchor = findAnchorUtil(series.samples, madeAtMs) ?? fcCurve.points[0].util_pred;
      forecastLineData.push([madeAtMs, anchor]);
      forecastBandLow.push([madeAtMs, anchor]);
      forecastBandHigh.push([madeAtMs, anchor]);
      bandTuples.push([madeAtMs, anchor, anchor]);

      for (const pt of fcCurve.points) {
        const t = Date.parse(pt.target_time);
        forecastLineData.push([t, pt.util_pred]);
        forecastBandLow.push([t, pt.util_low]);
        forecastBandHigh.push([t, pt.util_high]);
        bandTuples.push([t, pt.util_low, pt.util_high]);
        if (t > maxTs) maxTs = t;
      }
    }

    const linearLineData: [number, number][] = [];
    if (showLinear && linCurve && linCurve.points.length > 0) {
      const madeAtMs = Date.parse(linCurve.made_at);
      const anchor = findAnchorUtil(series.samples, madeAtMs) ?? linCurve.points[0].util_pred;
      linearLineData.push([madeAtMs, anchor]);
      for (const pt of linCurve.points) {
        const t = Date.parse(pt.target_time);
        linearLineData.push([t, pt.util_pred]);
        if (t > maxTs) maxTs = t;
      }
    }

    // Active ETA marker if forecast alert has an ETA inside chart span
    const activeForecastAlert = alerts.find(
      (a) => a.method === 'forecast' && a.eta && a.cleared_at === null,
    );
    const etaMs = activeForecastAlert?.eta ? Date.parse(activeForecastAlert.eta) : null;
    if (etaMs && etaMs > maxTs) {
      maxTs = etaMs + 5 * 60_000;
    }

    const spanMs = Math.max(60_000, maxTs - minTs);
    const paddedMaxTs = maxTs + Math.round(spanMs * 0.02);

    // MarkLines for thresholds and "Now"
    const markLineData: Array<Record<string, unknown>> = [
      {
        name: '95% saturation',
        yAxis: series.sat_threshold || 0.95,
        lineStyle: { color: '#b91c1c', width: 2, type: [8, 4, 2, 4] },
        label: {
          show: true,
          position: 'insideStartTop',
          formatter: '95% saturation threshold',
          color: '#991b1b',
          fontSize: 13,
          fontWeight: 600,
          backgroundColor: 'rgba(255,255,255,0.9)',
          padding: [2, 6],
          borderRadius: 3,
        },
      },
    ];

    if (showThresholds) {
      markLineData.push(
        {
          name: '90% threshold',
          yAxis: 0.9,
          lineStyle: { color: '#dc2626', width: 1.2, type: 'dotted', opacity: 0.55 },
          label: {
            show: true,
            position: 'insideStartBottom',
            formatter: '90%',
            color: '#b91c1c',
            fontSize: 13,
            backgroundColor: 'rgba(255,255,255,0.85)',
            padding: [1, 4],
          },
        },
        {
          name: '80% threshold',
          yAxis: 0.8,
          lineStyle: { color: '#d97706', width: 1.2, type: 'dotted', opacity: 0.65 },
          label: {
            show: true,
            position: 'insideStartBottom',
            formatter: '80%',
            color: '#92400e',
            fontSize: 13,
            backgroundColor: 'rgba(255,255,255,0.85)',
            padding: [1, 4],
          },
        },
      );
    }

    if (fcCurve && observedData.length > 0) {
      const nowMs = Date.parse(fcCurve.made_at);
      markLineData.push({
        name: 'Forecast origin',
        xAxis: nowMs,
        lineStyle: { color: '#0f766e', width: 1.5, type: 'dashed', opacity: 0.7 },
        label: {
          show: true,
          position: 'insideStartBottom',
          rotate: 0,
          distance: 22,
          formatter: `Now ${formatUtcTime(fcCurve.made_at)}`,
          color: '#0f766e',
          fontSize: 13,
          fontWeight: 600,
          backgroundColor: 'rgba(255,255,255,0.94)',
          borderColor: '#99f6e4',
          borderWidth: 1,
          borderRadius: 4,
          padding: [2, 6],
        },
      });
    }

    // MarkAreas for ground-truth intervals
    const markAreaData: Array<[Record<string, unknown>, Record<string, unknown>]> = [];
    if (showLabels && series.labels.length > 0) {
      series.labels.forEach((lbl: LabelInterval, idx: number) => {
        const startMs = Date.parse(lbl.start_time);
        const endMs = Math.min(Date.parse(lbl.end_time), paddedMaxTs);
        if (!Number.isFinite(startMs) || !Number.isFinite(endMs) || endMs <= minTs) return;
        const palette = LABEL_COLORS[lbl.kind] ?? { bg: 'rgba(100,116,139,0.08)', text: '#475569' };
        markAreaData.push([
          {
            name: formatKindLabel(lbl.kind),
            xAxis: Math.max(minTs, startMs),
            itemStyle: { color: palette.bg },
            label: {
              show: true,
              position: 'insideBottom',
              distance: idx % 2 === 0 ? 10 : 28,
              color: palette.text,
              fontSize: 13,
              fontWeight: 500,
              backgroundColor: 'rgba(255,255,255,0.82)',
              padding: [1, 5],
              borderRadius: 3,
            },
          },
          { xAxis: endMs },
        ]);
      });
    }

    // Scatter points for raised alarms
    const alarmPoints = alerts
      .filter((a) => {
        const t = Date.parse(a.raised_at);
        return Number.isFinite(t) && t >= minTs && t <= paddedMaxTs;
      })
      .map((a) => {
        const vis = METHOD_VISUALS[a.method] ?? { color: '#334155', symbol: 'circle', shapeLabel: 'Circle' };
        const isHighlighted = highlightedMethod === null || highlightedMethod === a.method;
        const showPointLabel =
          (highlightedMethod !== null && highlightedMethod === a.method) ||
          (highlightedMethod === null && (a.method === 'forecast' || a.method === 'thr90_1'));
        return {
          value: [Date.parse(a.raised_at), a.value],
          alertData: a,
          symbol: vis.symbol,
          symbolSize: highlightedMethod === a.method ? 16 : 12,
          itemStyle: {
            color: vis.color,
            borderColor: '#ffffff',
            borderWidth: 1.5,
            opacity: isHighlighted ? 1 : 0.25,
          },
          label: {
            show: showPointLabel,
            position: a.method === 'forecast' ? 'left' : 'right',
            distance: 8,
            formatter:
              a.method === 'forecast'
                ? `Forecast ${formatUtcTime(a.raised_at)}`
                : `${formatMethodShort(a.method)} ${formatUtcTime(a.raised_at)}`,
            color: vis.color,
            fontSize: 13,
            fontWeight: 600,
            backgroundColor: 'rgba(255,255,255,0.94)',
            borderColor: '#cbd5e1',
            borderWidth: 1,
            borderRadius: 4,
            padding: [2, 6],
          },
        };
      });

    const etaPoints =
      etaMs && Number.isFinite(etaMs)
        ? [
            {
              value: [etaMs, series.sat_threshold || 0.95],
              symbol: 'pin',
              symbolSize: 22,
              itemStyle: { color: '#0f766e', borderColor: '#ffffff', borderWidth: 1.5 },
              label: {
                show: true,
                position: 'top',
                distance: 4,
                formatter: `ETA ${formatUtcTime(new Date(etaMs).toISOString())}`,
                color: '#0f766e',
                fontSize: 13,
                fontWeight: 600,
                backgroundColor: 'rgba(240, 253, 250, 0.95)',
                borderColor: '#99f6e4',
                borderWidth: 1,
                borderRadius: 4,
                padding: [2, 6],
              },
            },
          ]
        : [];

    const seriesList: EChartsOption['series'] = [
      {
        name: 'Observed utilisation',
        type: 'line',
        data: observedData,
        showSymbol: false,
        smooth: false,
        lineStyle: { color: '#0f172a', width: 2.2 },
        itemStyle: { color: '#0f172a' },
        markLine: {
          silent: true,
          symbol: ['none', 'none'],
          data: markLineData as never,
        },
        markArea: {
          silent: true,
          data: markAreaData as never,
        },
        z: 3,
      },
    ];

    if (bandTuples.length >= 2) {
      seriesList.push(
        {
          name: 'Uncertainty band',
          type: 'custom',
          clip: true,
          silent: true,
          renderItem: (_params, api) => {
            // Draw the full confidence envelope once on index 0
            if (_params.dataIndex !== 0) return null;
            const upper: number[][] = [];
            const lower: number[][] = [];
            for (let i = 0; i < bandTuples.length; i += 1) {
              const t = bandTuples[i][0];
              const lo = bandTuples[i][1];
              const hi = bandTuples[i][2];
              upper.push(api.coord([t, hi]));
              lower.unshift(api.coord([t, lo]));
            }
            return {
              type: 'polygon',
              shape: { points: [...upper, ...lower] },
              style: { fill: 'rgba(15, 118, 110, 0.15)' },
            };
          },
          data: bandTuples,
          z: 1,
        },
        {
          name: 'Forecast lower bound',
          type: 'line',
          data: forecastBandLow,
          showSymbol: false,
          silent: true,
          lineStyle: { color: '#0f766e', width: 1, type: [2, 3], opacity: 0.6 },
          z: 2,
        },
        {
          name: 'Forecast upper bound',
          type: 'line',
          data: forecastBandHigh,
          showSymbol: false,
          silent: true,
          lineStyle: { color: '#0f766e', width: 1, type: [2, 3], opacity: 0.6 },
          z: 2,
        },
      );
    }

    if (forecastLineData.length >= 2) {
      seriesList.push({
        name: 'Forecast (ours)',
        type: 'line',
        data: forecastLineData,
        symbol: 'circle',
        symbolSize: 6,
        lineStyle: { color: '#0f766e', width: 2.5, type: [7, 4] },
        itemStyle: { color: '#0f766e' },
        z: 4,
      });
    }

    if (linearLineData.length >= 2) {
      seriesList.push({
        name: 'Linear baseline',
        type: 'line',
        data: linearLineData,
        symbol: 'none',
        lineStyle: { color: '#64748b', width: 2, type: [2, 4] },
        itemStyle: { color: '#64748b' },
        z: 3,
      });
    }

    if (alarmPoints.length > 0) {
      seriesList.push({
        name: 'Alarm markers',
        type: 'scatter',
        data: alarmPoints as never,
        z: 6,
      });
    }

    if (etaPoints.length > 0) {
      seriesList.push({
        name: 'Predicted ETA',
        type: 'scatter',
        data: etaPoints as never,
        z: 6,
      });
    }

    return {
      animation: false,
      grid: { left: 48, right: 24, top: 34, bottom: 52 },
      tooltip: {
        trigger: 'axis',
        backgroundColor: '#ffffff',
        borderColor: '#cbd5e1',
        borderWidth: 1,
        textStyle: { color: '#0f172a', fontSize: 13, fontFamily: 'Inter Variable, system-ui, sans-serif' },
        axisPointer: {
          type: 'line',
          lineStyle: { color: '#94a3b8', width: 1, type: 'dashed' },
        },
        formatter: (params: unknown) => {
          const items = Array.isArray(params) ? params : [params];
          if (items.length === 0) return '';
          const first = items[0] as { value?: unknown[] };
          const tsVal = Array.isArray(first?.value) ? Number(first.value[0]) : NaN;
          if (!Number.isFinite(tsVal)) return '';
          const iso = new Date(tsVal).toISOString();
          const lines: string[] = [
            `<div style="font-family:'JetBrains Mono Variable',monospace;font-weight:600;margin-bottom:4px;">${formatUtcTime(iso, true)} UTC</div>`,
          ];
          for (const rawItem of items) {
            const item = rawItem as {
              seriesName?: string;
              value?: unknown[];
              data?: { alertData?: AlertRecord };
            };
            if (!item.seriesName || item.seriesName === 'Uncertainty band') continue;
            if (item.seriesName === 'Alarm markers' && item.data?.alertData) {
              const al = item.data.alertData;
              lines.push(
                `<div><strong>Alarm (${formatMethodShort(al.method)}):</strong> ${formatKindLabel(al.kind)} at ${formatPercent(al.value)}</div>`,
              );
            } else if (item.seriesName === 'Predicted ETA') {
              lines.push(`<div><strong>Predicted 95% ETA</strong></div>`);
            } else if (Array.isArray(item.value)) {
              const u = Number(item.value[1]);
              if (item.seriesName === 'Observed utilisation') {
                const bps = Number(item.value[2]);
                lines.push(
                  `<div>Observed: <strong>${formatPercent(u)}</strong> (${formatBps(bps)})</div>`,
                );
              } else if (item.seriesName === 'Forecast (ours)') {
                lines.push(`<div>Forecast: <strong>${formatPercent(u)}</strong></div>`);
              } else if (item.seriesName === 'Forecast lower bound') {
                lines.push(`<div>Band low: ${formatPercent(u)}</div>`);
              } else if (item.seriesName === 'Forecast upper bound') {
                lines.push(`<div>Band high: ${formatPercent(u)}</div>`);
              } else if (item.seriesName === 'Linear baseline') {
                lines.push(`<div>Linear: ${formatPercent(u)}</div>`);
              }
            }
          }
          return lines.join('');
        },
      },
      xAxis: {
        type: 'time',
        min: minTs,
        max: paddedMaxTs,
        axisLine: { lineStyle: { color: '#cbd5e1' } },
        axisTick: { lineStyle: { color: '#cbd5e1' } },
        axisLabel: {
          color: '#475569',
          fontSize: 13,
          formatter: (val: number) => formatUtcTime(new Date(val).toISOString()),
        },
        splitLine: { show: true, lineStyle: { color: '#f1f5f9' } },
      },
      yAxis: {
        type: 'value',
        min: 0,
        max: 1.0,
        interval: 0.2,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: '#475569',
          fontSize: 13,
          formatter: (val: number) => `${Math.round(val * 100)}%`,
        },
        splitLine: { lineStyle: { color: '#e2e8f0' } },
      },
      dataZoom: [
        { type: 'inside', filterMode: 'none' },
        {
          type: 'slider',
          height: 18,
          bottom: 8,
          borderColor: '#e2e8f0',
          fillerColor: 'rgba(15, 118, 110, 0.12)',
          handleStyle: { color: '#0f766e' },
          textStyle: { color: '#475569', fontSize: 13 },
        },
      ],
      series: seriesList,
    };
  }, [series, alerts, highlightedMethod, showLinear, showThresholds, showLabels]);

  const forecastMinutes = useMemo(() => {
    const fcPts = series.forecasts.forecast?.points;
    if (fcPts && fcPts.length > 0) {
      const maxH = Math.max(...fcPts.map((p) => p.horizon));
      return Math.max(1, Math.round((maxH * series.interval_s) / 60));
    }
    return series.source === 'live' ? 4 : 60;
  }, [series.forecasts, series.interval_s, series.source]);

  return (
    <section className="rounded-lg border border-slate-200 bg-white px-4 py-2.5 sm:px-5">
      <div className="flex flex-wrap items-center justify-between gap-2 pb-1">
        <div className="flex flex-wrap items-baseline gap-x-3">
          <h2 className="text-[16px] font-semibold text-slate-900">
            Link utilisation &amp; {forecastMinutes}-minute forecast
          </h2>
          <p className="text-[13px] text-slate-600">
            <span className="font-mono text-slate-800">{series.link_id}</span> (
            <span className="tabular-nums">{formatBps(series.capacity_bps)}</span>,{' '}
            <span className="tabular-nums">{series.interval_s} s</span>)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-4 text-[13px] text-slate-700">
          {hasLinearForecast && (
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={showLinear}
                onChange={(e) => setShowLinear(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 accent-teal-700"
              />
              <span>Linear baseline</span>
            </label>
          )}
          <label className="inline-flex cursor-pointer items-center gap-1.5">
            <input
              type="checkbox"
              checked={showThresholds}
              onChange={(e) => setShowThresholds(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 accent-teal-700"
            />
            <span>80% / 90% lines</span>
          </label>
          {hasLabels && (
            <label className="inline-flex cursor-pointer items-center gap-1.5">
              <input
                type="checkbox"
                checked={showLabels}
                onChange={(e) => setShowLabels(e.target.checked)}
                className="h-3.5 w-3.5 rounded border-slate-300 accent-teal-700"
              />
              <span>Event bands</span>
            </label>
          )}
        </div>
      </div>

      <EChartBox
        option={option}
        resetKey={series.run_id}
        className="h-[295px] w-full xl:h-[310px] 2xl:h-[385px]"
        ariaLabel={`Utilisation time series and forecast chart for ${series.run_id}`}
      />

      {/* Explicit pattern + shape legend so chart is readable without colour alone */}
      <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-slate-200 pt-2 text-[13px] text-slate-700">
        <span className="inline-flex items-center gap-2">
          <span className="inline-block h-0.5 w-5 bg-slate-900" aria-hidden="true" />
          Observed
        </span>
        <span className="inline-flex items-center gap-2">
          <span
            className="inline-block h-0.5 w-5 border-t-2 border-dashed border-teal-700"
            aria-hidden="true"
          />
          Forecast &amp; uncertainty band
        </span>
        {hasLinearForecast && showLinear && (
          <span className="inline-flex items-center gap-2">
            <span
              className="inline-block h-0.5 w-5 border-t-2 border-dotted border-slate-500"
              aria-hidden="true"
            />
            Linear baseline
          </span>
        )}
        <span className="inline-flex items-center gap-2">
          <span
            className="inline-block h-0.5 w-5 border-t-2 border-dashed border-red-700"
            aria-hidden="true"
          />
          95% saturation
        </span>
        <span className="inline-flex items-center gap-1.5">
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <polygon points="6,1 11,6 6,11 1,6" fill="#0f766e" />
          </svg>
          Forecast alarm
        </span>
        <span className="inline-flex items-center gap-1.5">
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <polygon points="6,1 11,10 1,10" fill="#475569" />
          </svg>
          Linear alarm
        </span>
        <span className="inline-flex items-center gap-1.5">
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <circle cx="6" cy="6" r="4.5" fill="#d97706" />
          </svg>
          80% threshold
        </span>
        <span className="inline-flex items-center gap-1.5">
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <rect x="2" y="2" width="8" height="8" fill="#dc2626" />
          </svg>
          90% threshold
        </span>
        <span className="inline-flex items-center gap-1.5">
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <rect x="2" y="2" width="8" height="8" rx="2.5" fill="#1e293b" />
          </svg>
          Robust z anomaly
        </span>
      </div>
    </section>
  );
}

import { useCallback, useEffect, useMemo, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import { ApiError, getAlerts, getSeries, getTalkers } from '../api';
import { AlertsTable } from '../components/AlertsTable';
import { HeroSummaryPanel } from '../components/HeroSummaryPanel';
import {
  EmptyStatePanel,
  ErrorBanner,
  HonestyBadge,
  LoadingPanel,
} from '../components/StatusViews';
import { TalkersPanel } from '../components/TalkersPanel';
import { UtilisationChart } from '../components/UtilisationChart';
import type { AlertsResponse, SeriesResponse, TalkersResponse } from '../types';
import { deriveSaturationStory, formatAgeSeconds, formatBps, formatUtcTime } from '../utils/format';

interface LiveScreenProps {
  onDbStatusChange: (ok: boolean) => void;
}

export function LiveScreen({ onDbStatusChange }: LiveScreenProps) {
  const [series, setSeries] = useState<SeriesResponse | null>(null);
  const [alerts, setAlerts] = useState<AlertsResponse | null>(null);
  const [talkers, setTalkers] = useState<TalkersResponse | null>(null);
  const [talkerMinutes, setTalkerMinutes] = useState<number>(15);
  const [autoRefresh, setAutoRefresh] = useState<boolean>(true);
  const [highlightedMethod, setHighlightedMethod] = useState<string | null>(null);

  const [initialLoading, setInitialLoading] = useState<boolean>(true);
  const [missingRun, setMissingRun] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const fetchLive = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const [seriesRes, alertsRes, talkersRes] = await Promise.all([
          getSeries({ runId: 'live', linkId: 'uplink-live', limit: 2000 }, signal),
          getAlerts('live', 'uplink-live', signal),
          getTalkers('live', talkerMinutes, 10, signal),
        ]);
        onDbStatusChange(true);
        setErrorMsg(null);
        setMissingRun(false);
        setSeries(seriesRes);
        setAlerts(alertsRes);
        setTalkers(talkersRes);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof ApiError && err.status === 404) {
          onDbStatusChange(true);
          setErrorMsg(null);
          setMissingRun(true);
          setSeries(null);
          setAlerts(null);
          setTalkers(null);
        } else if (err instanceof ApiError && err.status === 503) {
          onDbStatusChange(false);
          setErrorMsg('Database is unavailable. Verify that timescaledb is healthy.');
        } else {
          setErrorMsg(err instanceof Error ? err.message : 'Failed to fetch live telemetry.');
        }
      } finally {
        setInitialLoading(false);
      }
    },
    [talkerMinutes, onDbStatusChange],
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchLive(controller.signal);
    if (!autoRefresh) return () => controller.abort();

    const timer = window.setInterval(() => {
      void fetchLive();
    }, 5000);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [fetchLive, autoRefresh]);

  const summary = useMemo(
    () => deriveSaturationStory(series, alerts?.alerts ?? [], talkers?.talkers ?? []),
    [series, alerts, talkers],
  );

  const latestTime = series?.samples.length ? series.samples[series.samples.length - 1].time : null;
  const ageText = formatAgeSeconds(latestTime);

  return (
    <div className="space-y-3">
      <section
        aria-label="Live virtual node telemetry controls"
        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-2"
      >
        <div className="flex flex-wrap items-center gap-3">
          <HonestyBadge
            label="Live virtual node · SNMP + NetFlow (scripted load)"
            tone="live"
          />
          {series && (
            <span className="font-mono text-[13px] text-slate-700">
              {series.link_id} · {formatBps(series.capacity_bps)} · {series.interval_s} s SNMP poll
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3 text-[13px] text-slate-700">
          {latestTime && (
            <span className="font-mono text-slate-700">
              Last sample: {formatUtcTime(latestTime, true)} UTC ({ageText})
            </span>
          )}
          <label className="inline-flex cursor-pointer items-center gap-2">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 accent-teal-700"
            />
            <span>Auto-refresh (5 s)</span>
          </label>
          <button
            type="button"
            onClick={() => void fetchLive()}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-[13px] font-medium text-slate-800 transition-colors duration-150 hover:bg-slate-100"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Refresh
          </button>
        </div>
      </section>

      {errorMsg && (
        <ErrorBanner
          title="Live telemetry unavailable"
          detail={errorMsg}
          onRetry={() => void fetchLive()}
        />
      )}

      {initialLoading ? (
        <LoadingPanel label="Checking live virtual node telemetry..." />
      ) : missingRun || !series || series.samples.length === 0 ? (
        <EmptyStatePanel
          title="Live virtual node is not streaming yet"
          description="The live profile runs a shaped virtual node (vnode), SNMP counter poller, and xenoeye NetFlow collector in Docker. Start the live containers and launch the scripted iperf3 ramp to see real counters and flows here."
          commands={[
            'docker compose --profile live up -d',
            'docker compose --profile live run --rm loadgen',
          ]}
          action={
            <button
              type="button"
              onClick={() => void fetchLive()}
              className="inline-flex items-center gap-2 rounded-md border border-teal-700 bg-teal-700 px-4 py-2 text-[14px] font-medium text-white transition-colors duration-150 hover:bg-teal-800"
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              Check for live data
            </button>
          }
        />
      ) : (
        <>
          <HeroSummaryPanel
            summary={summary}
            capacityBps={series.capacity_bps}
            highlightedMethod={highlightedMethod}
            onSelectMethod={setHighlightedMethod}
          />

          <UtilisationChart
            series={series}
            alerts={alerts?.alerts ?? []}
            highlightedMethod={highlightedMethod}
            showGroundTruthDefault={false}
          />

          <div className="rounded-lg border border-slate-200 bg-white px-4 py-2 text-[13px] text-slate-700">
            Live path note: with no multi-week historical baseline on the virtual node, the daily profile defaults to{' '}
            <span className="font-mono text-slate-900">s(t) = 0</span> and anomaly detection is off; forecasts track recent SNMP slope directly.
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="lg:col-span-6">
              <TalkersPanel
                talkers={talkers}
                minutes={talkerMinutes}
                onChangeMinutes={setTalkerMinutes}
                subtitle="Real NetFlow v5 records exported by xenoeye every 15 s"
              />
            </div>
            <div className="lg:col-span-6">
              <AlertsTable
                alerts={alerts?.alerts ?? []}
                highlightedMethod={highlightedMethod}
                onSelectMethod={setHighlightedMethod}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
}

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Play, RotateCcw, Square } from 'lucide-react';
import {
  ApiError,
  getAlerts,
  getRuns,
  getSeries,
  getTalkers,
  resetReplay,
  startReplay,
  stopReplay,
} from '../api';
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
import type {
  AlertsResponse,
  ReplayStatus,
  RunSummary,
  SeriesResponse,
  TalkersResponse,
} from '../types';
import { deriveSaturationStory } from '../utils/format';

interface ReplayScreenProps {
  replayStatus: ReplayStatus | null;
  onReplayStatusChange: (status: ReplayStatus) => void;
  onDbStatusChange: (ok: boolean) => void;
}

export function ReplayScreen({
  replayStatus,
  onReplayStatusChange,
  onDbStatusChange,
}: ReplayScreenProps) {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>('');
  const [series, setSeries] = useState<SeriesResponse | null>(null);
  const [alerts, setAlerts] = useState<AlertsResponse | null>(null);
  const [talkers, setTalkers] = useState<TalkersResponse | null>(null);
  const [talkerMinutes, setTalkerMinutes] = useState<number>(15);
  const [highlightedMethod, setHighlightedMethod] = useState<string | null>(null);

  const [scenario, setScenario] = useState<'demo' | 'eval'>('demo');
  const [seed, setSeed] = useState<number>(7);
  const [speed, setSpeed] = useState<number>(600);

  const [initialLoading, setInitialLoading] = useState<boolean>(true);
  const [controlBusy, setControlBusy] = useState<boolean>(false);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const selectedRunRef = useRef(selectedRunId);
  selectedRunRef.current = selectedRunId;

  const fetchAll = useCallback(
    async (signal?: AbortSignal) => {
      try {
        const runsRes = await getRuns(signal);
        onDbStatusChange(true);
        setErrorMsg(null);
        const syntheticRuns = runsRes.runs.filter((r) => r.source === 'synthetic');
        setRuns(syntheticRuns);

        let targetRun = selectedRunRef.current;
        if (!targetRun || !syntheticRuns.some((r) => r.run_id === targetRun)) {
          targetRun = syntheticRuns[0]?.run_id ?? '';
          setSelectedRunId(targetRun);
        }

        if (!targetRun) {
          setSeries(null);
          setAlerts(null);
          setTalkers(null);
          setInitialLoading(false);
          return;
        }

        const [seriesRes, alertsRes, talkersRes] = await Promise.all([
          getSeries({ runId: targetRun, limit: 15000 }, signal),
          getAlerts(targetRun, undefined, signal),
          getTalkers(targetRun, talkerMinutes, 10, signal),
        ]);
        setSeries(seriesRes);
        setAlerts(alertsRes);
        setTalkers(talkersRes);
      } catch (err) {
        if (err instanceof DOMException && err.name === 'AbortError') return;
        if (err instanceof ApiError && err.status === 503) {
          onDbStatusChange(false);
          setErrorMsg('Database is unavailable. Check that the timescaledb container is healthy.');
        } else if (err instanceof ApiError && err.status === 404) {
          setSelectedRunId('');
          setSeries(null);
        } else {
          setErrorMsg(err instanceof Error ? err.message : 'Unable to reach web API.');
        }
      } finally {
        setInitialLoading(false);
      }
    },
    [talkerMinutes, onDbStatusChange],
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchAll(controller.signal);
    const intervalMs = replayStatus?.running ? 1500 : 6000;
    const timer = window.setInterval(() => {
      void fetchAll();
    }, intervalMs);
    return () => {
      controller.abort();
      window.clearInterval(timer);
    };
  }, [fetchAll, selectedRunId, replayStatus?.running]);

  const handleStart = async () => {
    setControlBusy(true);
    setActionNotice(null);
    try {
      const nextStatus = await startReplay({ scenario, seed, speed });
      onReplayStatusChange(nextStatus);
      const targetId = `${scenario}-${seed}`;
      setSelectedRunId(targetId);
      setHighlightedMethod(null);
      window.setTimeout(() => {
        void fetchAll();
      }, 350);
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : 'Failed to start replay.');
    } finally {
      setControlBusy(false);
    }
  };

  const handleStop = async () => {
    setControlBusy(true);
    setActionNotice(null);
    try {
      const nextStatus = await stopReplay();
      onReplayStatusChange(nextStatus);
      await fetchAll();
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : 'Failed to stop replay.');
    } finally {
      setControlBusy(false);
    }
  };

  const handleReset = async () => {
    setControlBusy(true);
    setActionNotice(null);
    const targetId = selectedRunId || `${scenario}-${seed}`;
    try {
      const res = await resetReplay(targetId);
      onReplayStatusChange({
        running: res.running,
        run_id: res.run_id,
        scenario: null,
        seed: null,
        speed: null,
        error: null,
      });
      if (selectedRunId === targetId) {
        setSelectedRunId('');
      }
      setActionNotice(`Cleared run "${targetId}" from database.`);
      await fetchAll();
    } catch (err) {
      setActionNotice(err instanceof Error ? err.message : 'Failed to reset replay.');
    } finally {
      setControlBusy(false);
    }
  };

  const summary = useMemo(
    () => deriveSaturationStory(series, alerts?.alerts ?? [], talkers?.talkers ?? []),
    [series, alerts, talkers],
  );

  const isRunning = Boolean(replayStatus?.running);
  const activeError = replayStatus?.error || actionNotice;

  return (
    <div className="space-y-3">
      {/* Top context & replay control bar */}
      <section
        aria-label="Replay controls and run selection"
        className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-4 py-2"
      >
        <div className="flex flex-wrap items-center gap-2.5">
          <HonestyBadge label="Generated synthetic data · Replay mode" tone="synthetic" />
          <label className="inline-flex items-center gap-1.5 text-[13px] text-slate-700">
            <span className="font-medium">Run</span>
            <select
              value={selectedRunId}
              onChange={(e) => {
                setSelectedRunId(e.target.value);
                setHighlightedMethod(null);
              }}
              disabled={runs.length === 0}
              aria-label="Select replay run"
              className="rounded-md border border-slate-300 bg-white px-2.5 py-1 font-mono text-[13px] text-slate-900 disabled:bg-slate-100 disabled:text-slate-500"
            >
              {runs.length === 0 ? (
                <option value="">No synthetic runs</option>
              ) : (
                runs.map((run) => (
                  <option key={run.run_id} value={run.run_id}>
                    {run.run_id} · {run.link_id}
                  </option>
                ))
              )}
            </select>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <label className="inline-flex items-center gap-1.5 text-[13px] text-slate-700">
            <span>Scenario</span>
            <select
              value={scenario}
              onChange={(e) => setScenario(e.target.value as 'demo' | 'eval')}
              disabled={isRunning || controlBusy}
              aria-label="Replay scenario"
              className="rounded-md border border-slate-300 bg-white px-2 py-1 text-[13px] text-slate-900 disabled:bg-slate-100"
            >
              <option value="demo">demo (1d)</option>
              <option value="eval">eval (7d)</option>
            </select>
          </label>

          <label className="inline-flex items-center gap-1.5 text-[13px] text-slate-700">
            <span>Seed</span>
            <input
              type="number"
              min={0}
              value={seed}
              onChange={(e) => setSeed(Math.max(0, Number(e.target.value) || 0))}
              disabled={isRunning || controlBusy}
              aria-label="Replay seed"
              className="w-14 rounded-md border border-slate-300 bg-white px-2 py-1 font-mono text-[13px] text-slate-900 tabular-nums disabled:bg-slate-100"
            />
          </label>

          <label className="inline-flex items-center gap-1.5 text-[13px] text-slate-700">
            <span>Speed</span>
            <select
              value={speed}
              onChange={(e) => setSpeed(Number(e.target.value))}
              disabled={isRunning || controlBusy}
              aria-label="Replay speed"
              className="rounded-md border border-slate-300 bg-white px-2 py-1 font-mono text-[13px] text-slate-900 disabled:bg-slate-100"
            >
              <option value={60}>60x</option>
              <option value={300}>300x</option>
              <option value={600}>600x</option>
              <option value={1200}>1200x</option>
            </select>
          </label>

          {!isRunning ? (
            <button
              type="button"
              onClick={handleStart}
              disabled={controlBusy}
              className="inline-flex items-center gap-1.5 rounded-md border border-teal-700 bg-teal-700 px-3 py-1 text-[13px] font-medium text-white transition-colors duration-150 hover:bg-teal-800 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              Play
            </button>
          ) : (
            <button
              type="button"
              onClick={handleStop}
              disabled={controlBusy}
              className="inline-flex items-center gap-1.5 rounded-md border border-amber-700 bg-amber-600 px-3 py-1 text-[13px] font-medium text-white transition-colors duration-150 hover:bg-amber-700 disabled:opacity-60"
            >
              <Square className="h-3.5 w-3.5" aria-hidden="true" />
              Stop ({replayStatus?.speed ?? speed}x)
            </button>
          )}

          <button
            type="button"
            onClick={handleReset}
            disabled={controlBusy || (!selectedRunId && !replayStatus?.run_id)}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[13px] font-medium text-slate-700 transition-colors duration-150 hover:bg-slate-100 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />
            Reset
          </button>
        </div>
      </section>

      {errorMsg && (
        <ErrorBanner
          title="Connection issue"
          detail={errorMsg}
          onRetry={() => void fetchAll()}
        />
      )}

      {activeError && (
        <div
          role="status"
          className="rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-[14px] text-amber-900"
        >
          Replay note: {activeError}
        </div>
      )}

      {initialLoading ? (
        <LoadingPanel label="Loading replay telemetry..." />
      ) : !series || series.samples.length === 0 ? (
        <EmptyStatePanel
          title="No replay samples loaded yet"
          description="Click Play above to stream a generated synthetic day into TimescaleDB, or seed a run from the CLI. All data shown on this screen is synthetic and labelled as such."
          commands={[
            'docker compose run --rm sim python -m netmon.sim replay --scenario demo --seed 7 --speed 600',
          ]}
          action={
            <button
              type="button"
              onClick={handleStart}
              disabled={controlBusy}
              className="inline-flex items-center gap-2 rounded-md border border-teal-700 bg-teal-700 px-4 py-2 text-[14px] font-medium text-white transition-colors duration-150 hover:bg-teal-800"
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              Play demo replay (seed 7)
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
            showGroundTruthDefault={true}
          />

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <div className="lg:col-span-6">
              <TalkersPanel
                talkers={talkers}
                minutes={talkerMinutes}
                onChangeMinutes={setTalkerMinutes}
                subtitle="Synthetic flow records aggregated over the trailing window"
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

import { useCallback, useEffect, useState, type KeyboardEvent } from 'react';
import { Activity, BarChart3, BookOpen, PlayCircle } from 'lucide-react';
import { getHealth } from './api';
import { EvaluationScreen } from './screens/EvaluationScreen';
import { HowItWorksScreen } from './screens/HowItWorksScreen';
import { LiveScreen } from './screens/LiveScreen';
import { ReplayScreen } from './screens/ReplayScreen';
import type { ReplayStatus, TabId } from './types';

const TABS: { id: TabId; label: string; path: string; icon: typeof PlayCircle }[] = [
  { id: 'replay', label: 'Replay', path: '/', icon: PlayCircle },
  { id: 'live', label: 'Live', path: '/live', icon: Activity },
  { id: 'evaluation', label: 'Evaluation', path: '/evaluation', icon: BarChart3 },
  { id: 'how', label: 'How it works', path: '/how', icon: BookOpen },
];

function initialTabFromLocation(): TabId {
  if (typeof window === 'undefined') return 'replay';
  const path = window.location.pathname.replace(/\/+$/, '') || '/';
  const match = TABS.find((t) => t.path === path);
  return match ? match.id : 'replay';
}

export default function App() {
  const [tab, setTab] = useState<TabId>(initialTabFromLocation);
  const [dbOk, setDbOk] = useState<boolean>(true);
  const [apiReachable, setApiReachable] = useState<boolean>(true);
  const [replayStatus, setReplayStatus] = useState<ReplayStatus | null>(null);

  const selectTab = useCallback((next: TabId) => {
    setTab(next);
    const found = TABS.find((t) => t.id === next);
    if (found && typeof window !== 'undefined' && window.location.pathname !== found.path) {
      window.history.replaceState(null, '', found.path);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const pollHealth = async () => {
      try {
        const res = await getHealth();
        if (!active) return;
        setApiReachable(true);
        setDbOk(res.db === 'ok');
        setReplayStatus(res.replay);
      } catch {
        if (!active) return;
        setApiReachable(false);
      }
    };
    void pollHealth();
    const timer = window.setInterval(() => {
      void pollHealth();
    }, replayStatus?.running ? 1500 : 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [replayStatus?.running]);

  const handleTabKeyDown = (e: KeyboardEvent<HTMLButtonElement>, idx: number) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      selectTab(TABS[(idx + 1) % TABS.length].id);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      selectTab(TABS[(idx - 1 + TABS.length) % TABS.length].id);
    } else if (e.key === 'Home') {
      e.preventDefault();
      selectTab(TABS[0].id);
    } else if (e.key === 'End') {
      e.preventDefault();
      selectTab(TABS[TABS.length - 1].id);
    }
  };

  const statusTone = !apiReachable
    ? { dot: 'bg-red-600', badge: 'border-red-200 bg-red-50 text-red-800', label: 'API offline' }
    : !dbOk
      ? { dot: 'bg-amber-600', badge: 'border-amber-200 bg-amber-50 text-amber-900', label: 'DB unavailable' }
      : { dot: 'bg-emerald-600', badge: 'border-slate-200 bg-slate-50 text-slate-800', label: 'TimescaleDB connected' };

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-2 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-md border border-teal-800 bg-teal-700 text-white">
              <Activity className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-[16px] font-semibold leading-tight text-slate-900">
                netmon — Link Monitoring &amp; Saturation Forecasting
              </h1>
              <p className="text-[13px] leading-tight text-slate-600">
                Early saturation warning compared against static thresholds
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <nav
              aria-label="Primary"
              role="tablist"
              className="flex flex-wrap gap-1.5"
            >
              {TABS.map(({ id, label, icon: Icon }, idx) => {
                const active = tab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    role="tab"
                    id={`tab-${id}`}
                    aria-selected={active}
                    aria-controls={`panel-${id}`}
                    onClick={() => selectTab(id)}
                    onKeyDown={(e) => handleTabKeyDown(e, idx)}
                    className={`inline-flex items-center gap-1.5 rounded-md border px-3 py-1.5 text-[14px] font-medium transition-colors duration-150 ${
                      active
                        ? 'border-teal-700 bg-teal-700 text-white'
                        : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{label}</span>
                  </button>
                );
              })}
            </nav>

            <span
              className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-[13px] font-medium ${statusTone.badge}`}
            >
              <span className={`h-2 w-2 rounded-full ${statusTone.dot}`} aria-hidden="true" />
              <span>{statusTone.label}</span>
            </span>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-4 py-3 sm:px-6">
        <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
          {tab === 'replay' && (
            <ReplayScreen
              replayStatus={replayStatus}
              onReplayStatusChange={setReplayStatus}
              onDbStatusChange={setDbOk}
            />
          )}
          {tab === 'live' && <LiveScreen onDbStatusChange={setDbOk} />}
          {tab === 'evaluation' && <EvaluationScreen onDbStatusChange={setDbOk} />}
          {tab === 'how' && <HowItWorksScreen />}
        </div>
      </main>
    </div>
  );
}

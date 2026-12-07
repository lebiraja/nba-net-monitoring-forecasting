import { useState } from 'react';
import { Activity, BarChart3, BookOpen, PlayCircle } from 'lucide-react';

type Tab = 'replay' | 'live' | 'evaluation' | 'how';

const TABS: { id: Tab; label: string; icon: typeof PlayCircle }[] = [
  { id: 'replay', label: 'Replay', icon: PlayCircle },
  { id: 'live', label: 'Live', icon: Activity },
  { id: 'evaluation', label: 'Evaluation', icon: BarChart3 },
  { id: 'how', label: 'How it works', icon: BookOpen },
];

export default function App() {
  const [tab, setTab] = useState<Tab>('replay');

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-6 py-4">
          <div>
            <h1 className="text-lg font-semibold text-slate-900">
              netmon — Link Monitoring &amp; Saturation Forecasting
            </h1>
            <p className="text-sm text-slate-600">
              Early saturation warning compared against static thresholds.
            </p>
          </div>
          <nav aria-label="Primary" className="flex gap-2">
            {TABS.map(({ id, label, icon: Icon }) => {
              const active = tab === id;
              return (
                <button
                  key={id}
                  type="button"
                  onClick={() => setTab(id)}
                  className={`inline-flex items-center gap-2 rounded-md border px-3 py-2 text-sm font-medium transition-colors duration-150 ${
                    active
                      ? 'border-teal-700 bg-teal-700 text-white'
                      : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-100'
                  }`}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                  {label}
                </button>
              );
            })}
          </nav>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-6 py-6">
        <section className="rounded-lg border border-slate-200 bg-white p-6">
          <h2 className="text-base font-semibold text-slate-900">
            {TABS.find((t) => t.id === tab)?.label}
          </h2>
          <p className="mt-2 text-sm text-slate-600">
            Dashboard scaffold ready. Replay and evaluation views use generated synthetic data; live view reads the virtual node.
          </p>
        </section>
      </main>
    </div>
  );
}

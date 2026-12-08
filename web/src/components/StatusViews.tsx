import type { ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, Database, Info, RefreshCw, ShieldAlert } from 'lucide-react';

export function HonestyBadge({
  label,
  tone = 'synthetic',
}: {
  label: string;
  tone?: 'synthetic' | 'live' | 'cached';
}) {
  const styles =
    tone === 'live'
      ? 'border-teal-200 bg-teal-50 text-teal-900'
      : 'border-slate-300 bg-slate-100 text-slate-800';

  return (
    <span
      className={`inline-flex items-center gap-2 rounded-md border px-3 py-1 text-[13px] font-medium ${styles}`}
    >
      <Database className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function SeverityBadge({
  severity,
  label,
}: {
  severity: 'ok' | 'warn' | 'critical' | 'neutral';
  label: string;
}) {
  const map = {
    ok: {
      cls: 'border-emerald-200 bg-emerald-50 text-emerald-800',
      Icon: CheckCircle2,
    },
    warn: {
      cls: 'border-amber-200 bg-amber-50 text-amber-900',
      Icon: AlertTriangle,
    },
    critical: {
      cls: 'border-red-200 bg-red-50 text-red-800',
      Icon: ShieldAlert,
    },
    neutral: {
      cls: 'border-slate-200 bg-slate-100 text-slate-700',
      Icon: Info,
    },
  }[severity];

  const Icon = map.Icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[13px] font-medium ${map.cls}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function ErrorBanner({
  title,
  detail,
  onRetry,
}: {
  title: string;
  detail: string;
  onRetry?: () => void;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-red-900"
    >
      <div className="flex items-start gap-3">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-red-700" aria-hidden="true" />
        <div>
          <p className="text-[15px] font-semibold">{title}</p>
          <p className="text-[14px] text-red-800">{detail}</p>
        </div>
      </div>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-2 rounded-md border border-red-300 bg-white px-3 py-1.5 text-[14px] font-medium text-red-900 transition-colors duration-150 hover:bg-red-100"
        >
          <RefreshCw className="h-4 w-4" aria-hidden="true" />
          Retry
        </button>
      )}
    </div>
  );
}

export function EmptyStatePanel({
  title,
  description,
  commands,
  action,
}: {
  title: string;
  description: string;
  commands?: string[];
  action?: ReactNode;
}) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-8">
      <div className="max-w-2xl space-y-4">
        <div className="inline-flex items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-3 py-1 text-[13px] font-medium text-slate-700">
          <Info className="h-4 w-4 text-teal-700" aria-hidden="true" />
          <span>No data available yet</span>
        </div>
        <h2 className="text-[20px] font-semibold text-slate-900">{title}</h2>
        <p className="text-[15px] leading-relaxed text-slate-700">{description}</p>
        {commands && commands.length > 0 && (
          <div className="rounded-md border border-slate-200 bg-slate-50 p-4 font-mono text-[13px] text-slate-800">
            {commands.map((cmd) => (
              <div key={cmd} className="leading-7">
                $ {cmd}
              </div>
            ))}
          </div>
        )}
        {action && <div className="pt-2">{action}</div>}
      </div>
    </section>
  );
}

export function LoadingPanel({ label }: { label: string }) {
  return (
    <section
      aria-busy="true"
      className="flex min-h-[420px] items-center justify-center rounded-lg border border-slate-200 bg-white p-8"
    >
      <div className="flex items-center gap-3 text-[15px] text-slate-700">
        <RefreshCw className="h-5 w-5 animate-spin text-teal-700" aria-hidden="true" />
        <span>{label}</span>
      </div>
    </section>
  );
}

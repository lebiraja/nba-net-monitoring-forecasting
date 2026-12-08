import {
  METHOD_VISUALS,
  type SaturationSummary,
  formatBps,
  formatMethodShort,
  formatPercent,
  formatUtcTime,
} from '../utils/format';
import { SeverityBadge } from './StatusViews';

interface HeroSummaryPanelProps {
  summary: SaturationSummary;
  capacityBps: number;
  highlightedMethod: string | null;
  onSelectMethod: (method: string | null) => void;
}

export function HeroSummaryPanel({
  summary,
  capacityBps,
  highlightedMethod,
  onSelectMethod,
}: HeroSummaryPanelProps) {
  const heroToneClasses = {
    ok: 'border-emerald-200 bg-emerald-50/40',
    warn: 'border-amber-200 bg-amber-50/50',
    critical: 'border-red-200 bg-red-50/50',
    neutral: 'border-slate-200 bg-white',
  }[summary.severity];

  return (
    <section
      aria-label="Saturation readout and method comparison"
      className="grid grid-cols-1 gap-3 lg:grid-cols-12"
    >
      {/* Left: Plain-English takeaway + method comparison strip */}
      <div className="flex flex-col justify-between rounded-lg border border-slate-200 bg-white px-4 py-2.5 lg:col-span-8">
        <div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[14px] font-semibold text-slate-900">What is happening</h2>
            {highlightedMethod && (
              <button
                type="button"
                onClick={() => onSelectMethod(null)}
                className="text-[13px] font-medium text-teal-700 underline hover:text-teal-900"
              >
                Show all markers
              </button>
            )}
          </div>
          <p className="mt-1 text-[14px] leading-snug text-slate-800">
            {summary.soWhatSentence}
          </p>
        </div>

        {summary.methodSummary.length > 0 && (
          <div className="mt-2 border-t border-slate-200 pt-2">
            <div className="mb-1 flex items-center justify-between text-[13px] text-slate-600">
              <span className="font-medium text-slate-700">
                Alarm timing by method (click to highlight)
              </span>
              <span>UTC</span>
            </div>
            <div className="grid grid-cols-2 gap-1 sm:grid-cols-4">
              {summary.methodSummary.map((item) => {
                const vis = METHOD_VISUALS[item.method];
                const isSelected = highlightedMethod === item.method;
                const chipLabel =
                  item.method === 'forecast' ? 'Forecast' : formatMethodShort(item.method);
                const leadTooltip =
                  item.raisedAt && item.leadMin != null
                    ? `${item.label}: raised ${formatUtcTime(item.raisedAt)} UTC (${item.leadMin}m lead)`
                    : `${item.label}: quiet`;
                return (
                  <button
                    key={item.method}
                    type="button"
                    title={leadTooltip}
                    onClick={() => onSelectMethod(isSelected ? null : item.method)}
                    aria-pressed={isSelected}
                    className={`flex items-center justify-between gap-1 rounded-md border px-2 py-0.5 text-left text-[13px] transition-colors duration-150 ${
                      isSelected
                        ? 'border-teal-700 bg-teal-50 text-slate-900'
                        : 'border-slate-200 bg-slate-50/70 text-slate-800 hover:bg-slate-100'
                    }`}
                  >
                    <span className="flex items-center gap-1.5 whitespace-nowrap font-medium">
                      <span
                        className="inline-block h-2 w-2 shrink-0 rounded-sm"
                        style={{ backgroundColor: vis?.color ?? '#475569' }}
                        aria-hidden="true"
                      />
                      <span>{chipLabel}</span>
                    </span>
                    <span className="shrink-0 font-mono tabular-nums text-slate-700">
                      {item.raisedAt ? (
                        <>
                          {formatUtcTime(item.raisedAt)}
                          {item.leadMin != null ? ` (${item.leadMin}m)` : ''}
                        </>
                      ) : (
                        <span className="font-sans text-slate-500">Quiet</span>
                      )}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Right: Dominant Hero Readout Card */}
      <div
        className={`flex flex-col justify-between rounded-lg border px-4 py-2.5 lg:col-span-4 ${heroToneClasses}`}
      >
        <div className="flex items-center justify-between gap-3">
          <span className="text-[14px] font-medium text-slate-700">{summary.heroPrefix}</span>
          <SeverityBadge severity={summary.severity} label={summary.badgeLabel} />
        </div>

        <div className="my-1">
          <div className="flex flex-wrap items-baseline gap-2.5">
            <span
              data-testid="hero-readout-value"
              className="text-[36px] font-semibold leading-none tracking-tight text-slate-900 tabular-nums xl:text-[40px]"
            >
              {summary.heroValue}
            </span>
            {summary.heroSuffix && (
              <span className="text-[15px] font-medium text-slate-700">{summary.heroSuffix}</span>
            )}
          </div>
          <p className="mt-1 text-[13px] text-slate-700">{summary.detailLine}</p>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-t border-slate-200/80 pt-2 text-[13px] text-slate-700 tabular-nums">
          <span>
            Current:{' '}
            <strong className="font-semibold text-slate-900">
              {formatPercent(summary.latestUtil)}
            </strong>{' '}
            ({formatBps(summary.latestBps)})
          </span>
          <span>
            Cap:{' '}
            <strong className="font-semibold text-slate-900">{formatBps(capacityBps)}</strong>
          </span>
          <span className="font-mono text-slate-700">
            Now: {formatUtcTime(summary.latestTime, true)} UTC
          </span>
        </div>
      </div>
    </section>
  );
}

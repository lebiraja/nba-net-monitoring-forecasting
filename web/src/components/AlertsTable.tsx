import type { AlertRecord } from '../types';
import {
  METHOD_VISUALS,
  formatKindLabel,
  formatMethodShort,
  formatPercent,
  formatUtcTime,
} from '../utils/format';

interface AlertsTableProps {
  alerts: AlertRecord[];
  highlightedMethod: string | null;
  onSelectMethod: (method: string | null) => void;
}

export function AlertsTable({
  alerts,
  highlightedMethod,
  onSelectMethod,
}: AlertsTableProps) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
      <div className="pb-3">
        <h2 className="text-[17px] font-semibold text-slate-900">Alert history</h2>
        <p className="text-[13px] text-slate-600">
          Episodes recorded in <span className="font-mono">alerts</span> (data timestamps in UTC)
        </p>
      </div>

      {alerts.length === 0 ? (
        <div className="rounded-md border border-slate-200 bg-slate-50 px-4 py-6 text-[14px] text-slate-700">
          No alarms have fired on this run yet.
        </div>
      ) : (
        <div className="max-h-[340px] overflow-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead className="sticky top-0 bg-white">
              <tr className="border-b border-slate-200 text-slate-600">
                <th scope="col" className="py-2 pr-3 font-medium">
                  Method
                </th>
                <th scope="col" className="py-2 pr-3 font-medium">
                  Kind
                </th>
                <th scope="col" className="py-2 pr-3 font-medium">
                  Raised
                </th>
                <th scope="col" className="py-2 pr-3 text-right font-medium">
                  Util
                </th>
                <th scope="col" className="py-2 font-medium">
                  Status / ETA
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {alerts.map((al) => {
                const vis = METHOD_VISUALS[al.method];
                const isSelected = highlightedMethod === al.method;
                const active = al.cleared_at === null;
                return (
                  <tr
                    key={`${al.method}-${al.kind}-${al.raised_at}`}
                    onClick={() => onSelectMethod(isSelected ? null : al.method)}
                    className={`cursor-pointer transition-colors duration-150 ${
                      isSelected ? 'bg-teal-50/70' : 'hover:bg-slate-50'
                    }`}
                  >
                    <td className="whitespace-nowrap py-2.5 pr-3 font-medium text-slate-900">
                      <span className="inline-flex items-center gap-2">
                        <span
                          className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm"
                          style={{ backgroundColor: vis?.color ?? '#475569' }}
                          aria-hidden="true"
                        />
                        {formatMethodShort(al.method)}
                      </span>
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3 text-slate-700">
                      {formatKindLabel(al.kind)}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3 font-mono tabular-nums text-slate-800">
                      {formatUtcTime(al.raised_at)}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-3 text-right tabular-nums text-slate-900">
                      {formatPercent(al.value)}
                    </td>
                    <td className="whitespace-nowrap py-2.5">
                      {active ? (
                        <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-medium text-amber-900">
                          Active
                          {al.eta ? (
                            <span className="font-mono">· ETA {formatUtcTime(al.eta)}</span>
                          ) : null}
                        </span>
                      ) : (
                        <span className="whitespace-nowrap font-mono text-slate-600">
                          Cleared {formatUtcTime(al.cleared_at)}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

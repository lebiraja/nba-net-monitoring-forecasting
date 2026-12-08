import type { TalkersResponse } from '../types';
import { formatBytes, formatProtoPort, formatUtcTime } from '../utils/format';

interface TalkersPanelProps {
  talkers: TalkersResponse | null;
  minutes: number;
  onChangeMinutes: (m: number) => void;
  subtitle?: string;
}

export function TalkersPanel({
  talkers,
  minutes,
  onChangeMinutes,
  subtitle,
}: TalkersPanelProps) {
  const rows = talkers?.talkers ?? [];

  return (
    <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-3">
        <div>
          <h2 className="text-[17px] font-semibold text-slate-900">Top talkers</h2>
          <p className="text-[13px] text-slate-600">
            {subtitle ?? 'Flow volume aggregated from uplink_flows'}
            {talkers?.as_of ? (
              <span className="ml-2 font-mono text-slate-700">
                (as of {formatUtcTime(talkers.as_of, true)} UTC)
              </span>
            ) : null}
          </p>
        </div>

        <label className="inline-flex items-center gap-2 text-[13px] text-slate-700">
          <span>Window</span>
          <select
            value={minutes}
            onChange={(e) => onChangeMinutes(Number(e.target.value))}
            aria-label="Top talkers window"
            className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-[13px] text-slate-900"
          >
            <option value={5}>Last 5 min</option>
            <option value={15}>Last 15 min</option>
            <option value={30}>Last 30 min</option>
            <option value={60}>Last 60 min</option>
          </select>
        </label>
      </div>

      {rows.length === 0 ? (
        <div className="rounded-md border border-slate-200 bg-slate-50 px-4 py-6 text-[14px] text-slate-700">
          No flow records found in the last {minutes} minutes for this run.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-slate-200 text-slate-600">
                <th scope="col" className="py-2 pr-2 font-medium">
                  Source host
                </th>
                <th scope="col" className="py-2 pr-2 font-medium">
                  Destination
                </th>
                <th scope="col" className="py-2 pr-2 font-medium">
                  Proto / Port
                </th>
                <th scope="col" className="py-2 pr-2 text-right font-medium">
                  Volume
                </th>
                <th scope="col" className="py-2 pl-1 font-medium">
                  Share
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((row, idx) => {
                const pct = Math.max(0, Math.min(100, row.share * 100));
                const isDominant = idx === 0 && row.share >= 0.3;
                return (
                  <tr
                    key={`${row.src_host}-${row.dst_host}-${row.proto}-${row.dst_port}`}
                    className={isDominant ? 'bg-teal-50/40' : undefined}
                  >
                    <td className="whitespace-nowrap py-2.5 pr-2 font-mono text-slate-900">
                      {row.src_host}
                      {isDominant && (
                        <span className="ml-1.5 inline-block rounded border border-teal-200 bg-teal-50 px-1.5 py-0.5 font-sans text-[13px] font-medium text-teal-800">
                          Top
                        </span>
                      )}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-2 font-mono text-slate-700">
                      {row.dst_host}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-2 font-mono text-slate-700">
                      {formatProtoPort(row.proto, row.dst_port)}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pr-2 text-right tabular-nums text-slate-900">
                      {formatBytes(row.octets)}
                    </td>
                    <td className="whitespace-nowrap py-2.5 pl-1">
                      <div className="flex items-center gap-2">
                        <div className="h-2 w-14 overflow-hidden rounded-full bg-slate-100 xl:w-16">
                          <div
                            className="h-full rounded-full bg-teal-700"
                            style={{ width: `${pct.toFixed(1)}%` }}
                          />
                        </div>
                        <span className="w-12 text-right tabular-nums font-medium text-slate-800">
                          {pct.toFixed(1)}%
                        </span>
                      </div>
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

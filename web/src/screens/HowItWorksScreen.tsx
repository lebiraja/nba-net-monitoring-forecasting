import { useEffect, useState } from 'react';
import { getParams } from '../api';
import { HonestyBadge } from '../components/StatusViews';
import type { ParamsResponse } from '../types';

export function HowItWorksScreen() {
  const [params, setParams] = useState<ParamsResponse | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    void getParams(controller.signal)
      .then((res) => setParams(res))
      .catch(() => {
        // Optional endpoint in offline/mocked unit tests; keep table omitted until loaded.
      });
    return () => controller.abort();
  }, []);

  const syn = params?.synthetic;
  const live = params?.live;

  const methodSteps = [
    {
      step: 'Step 1',
      title: 'Learn the daily baseline s(t)',
      body: 'From 14 days of history (split between weekdays and weekends), compute the median utilisation per minute of day smoothed with a 15-minute centred window, plus 30-minute MAD spread. In live mode without history, s(t) defaults to 0.',
      formula: 'residual r(t) = util(t) - s(t)',
    },
    {
      step: 'Step 2',
      title: 'Fit a robust trend over recent residuals',
      body: syn && live
        ? `Over the last window of residuals (${syn.window} min synthetic, ${Math.round((live.window * live.interval_s) / 60)} min live), compute a median-based Theil-Sen slope with a 90% confidence interval. To prevent noise chasing, the slope is set to 0 unless the interval excludes zero.`
        : 'Over the recent residual window, compute a median-based Theil-Sen slope with a 90% confidence interval. To prevent noise chasing, the slope is set to 0 unless the interval excludes zero.',
      formula: 'slope = theilslopes(r, x, 0.90) if 0 not in CI else 0',
    },
    {
      step: 'Step 3',
      title: 'Project damped forecast & confirm ETA',
      body: syn && live
        ? `Project forward up to ${syn.horizon} min synthetic (${Math.round((live.horizon * live.interval_s) / 60)} min live) by damping the slope with phi = ${syn.phi} per step and adding back s(t+h). Raise a warning with predicted ETA after ${syn.warn_confirm} consecutive crossings of 95% (synthetic) or ${live.warn_confirm} (live).`
        : 'Project forward across the configured horizon by damping the slope with phi per step and adding back the expected baseline s(t+h). Raise a warning with predicted ETA after warn_confirm consecutive crossings of 95%.',
      formula: 'pred(h) = clip(s(t+h) + level + slope * sum(phi^k), 0, 1)',
    },
    {
      step: 'Step 4',
      title: 'Score honestly against baselines',
      body: 'Feed the exact same causal stream to an undamped OLS linear forecaster, static 80% / 90% thresholds (1-sample and 5-sample confirm), and a robust z-score anomaly detector, then benchmark on unseen synthetic seeds.',
      formula: 'z = r / max(1.4826 * MAD, mad_floor)',
    },
  ];

  return (
    <div className="space-y-4">
      <section className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4 md:flex-nowrap">
          <div>
            <h2 className="text-[18px] font-semibold text-slate-900">
              How netmon works: two collectors, one database, causal models
            </h2>
            <p className="mt-1 text-[15px] text-slate-700">
              Both synthetic replays and live virtual-node telemetry write into the same TimescaleDB
              tables, so the exact same forecasting and anomaly detectors score every run without
              look-ahead.
            </p>
          </div>
          <div className="shrink-0">
            <HonestyBadge label="Architecture & method reference" tone="synthetic" />
          </div>
        </div>

        {/* Crisp hand-crafted SVG pipeline diagram */}
        <div className="mt-5 overflow-x-auto rounded-lg border border-slate-200 bg-slate-50/70 p-4">
          <svg
            viewBox="0 0 1120 390"
            className="mx-auto block w-full min-w-[780px] max-w-[1120px]"
            role="img"
            aria-label="netmon system pipeline diagram showing live virtual node path, synthetic replay path, TimescaleDB, online analyzer, evaluator, and web dashboard"
          >
            <defs>
              <marker
                id="arrow-slate"
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#475569" />
              </marker>
              <marker
                id="arrow-teal"
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M 0 1.5 L 9 5 L 0 8.5 z" fill="#0f766e" />
              </marker>
            </defs>

            {/* Live path group frame */}
            <rect
              x="16"
              y="16"
              width="530"
              height="182"
              rx="8"
              fill="#ffffff"
              stroke="#99f6e4"
              strokeWidth="1.5"
            />
            <text x="32" y="40" fill="#115e59" fontSize="14" fontWeight="600">
              Live path (virtual node telemetry)
            </text>

            {/* loadgen */}
            <rect x="32" y="64" width="136" height="72" rx="6" fill="#f8fafc" stroke="#cbd5e1" />
            <text x="100" y="92" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              loadgen
            </text>
            <text
              x="100"
              y="114"
              textAnchor="middle"
              fill="#475569"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              iperf3 UDP ramp
            </text>

            {/* vnode */}
            <rect x="204" y="56" width="160" height="88" rx="6" fill="#f0fdfa" stroke="#0f766e" />
            <text x="284" y="84" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              vnode
            </text>
            <text
              x="284"
              y="105"
              textAnchor="middle"
              fill="#334155"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              tbf 10 Mbps
            </text>
            <text
              x="284"
              y="125"
              textAnchor="middle"
              fill="#475569"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              snmpd + softflowd
            </text>

            {/* poller */}
            <rect x="400" y="42" width="130" height="60" rx="6" fill="#ffffff" stroke="#cbd5e1" />
            <text x="465" y="67" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              poller
            </text>
            <text
              x="465"
              y="87"
              textAnchor="middle"
              fill="#475569"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              SNMP v2c · 15 s
            </text>

            {/* xenoeye */}
            <rect x="400" y="118" width="130" height="64" rx="6" fill="#ffffff" stroke="#cbd5e1" />
            <text x="465" y="143" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              xenoeye
            </text>
            <text
              x="465"
              y="163"
              textAnchor="middle"
              fill="#475569"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              NetFlow v5 :2055
            </text>

            {/* Replay path group frame */}
            <rect
              x="16"
              y="222"
              width="530"
              height="146"
              rx="8"
              fill="#ffffff"
              stroke="#cbd5e1"
              strokeWidth="1.5"
            />
            <text x="32" y="248" fill="#334155" fontSize="14" fontWeight="600">
              Replay &amp; benchmark path (generated synthetic data)
            </text>

            {/* sim */}
            <rect x="28" y="274" width="248" height="72" rx="6" fill="#f8fafc" stroke="#cbd5e1" />
            <text x="152" y="302" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              sim (generator + replayer)
            </text>
            <text
              x="152"
              y="324"
              textAnchor="middle"
              fill="#475569"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              14-day history + test @ speed
            </text>

            {/* evaluate */}
            <rect x="316" y="274" width="214" height="72" rx="6" fill="#f8fafc" stroke="#cbd5e1" />
            <text x="423" y="302" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              evaluate (offline)
            </text>
            <text
              x="423"
              y="324"
              textAnchor="middle"
              fill="#475569"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              eval_report + eval_results
            </text>

            {/* TimescaleDB */}
            <rect
              x="608"
              y="96"
              width="216"
              height="196"
              rx="8"
              fill="#ffffff"
              stroke="#0f766e"
              strokeWidth="2"
            />
            <text x="716" y="128" textAnchor="middle" fill="#0f172a" fontSize="16" fontWeight="700">
              TimescaleDB
            </text>
            <text
              x="716"
              y="156"
              textAnchor="middle"
              fill="#334155"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              link_samples
            </text>
            <text
              x="716"
              y="180"
              textAnchor="middle"
              fill="#334155"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              uplink_flows
            </text>
            <text
              x="716"
              y="204"
              textAnchor="middle"
              fill="#0f766e"
              fontSize="13"
              fontWeight="600"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              forecasts · alerts
            </text>
            <text
              x="716"
              y="228"
              textAnchor="middle"
              fill="#334155"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              labels · eval_results
            </text>
            <text x="716" y="266" textAnchor="middle" fill="#475569" fontSize="13">
              One schema for both paths
            </text>

            {/* analyzer */}
            <rect x="886" y="34" width="214" height="104" rx="8" fill="#f0fdfa" stroke="#0f766e" />
            <text x="993" y="64" textAnchor="middle" fill="#0f172a" fontSize="15" fontWeight="700">
              analyzer (1 s loop)
            </text>
            <text x="993" y="88" textAnchor="middle" fill="#334155" fontSize="13">
              Theil-Sen damped forecast
            </text>
            <text x="993" y="110" textAnchor="middle" fill="#475569" fontSize="13">
              linear · thr80/90 · robust_z
            </text>

            {/* Web UI */}
            <rect
              x="886"
              y="168"
              width="214"
              height="96"
              rx="8"
              fill="#0f766e"
              stroke="#0f766e"
            />
            <text x="993" y="200" textAnchor="middle" fill="#ffffff" fontSize="15" fontWeight="700">
              FastAPI + React UI
            </text>
            <text
              x="993"
              y="224"
              textAnchor="middle"
              fill="#ccfbf1"
              fontSize="13"
              fontFamily="JetBrains Mono Variable, monospace"
            >
              :8088 · /api/* + ECharts
            </text>
            <text x="993" y="246" textAnchor="middle" fill="#f0fdfa" fontSize="13">
              Primary panel demo view
            </text>

            {/* Grafana */}
            <rect x="886" y="286" width="214" height="72" rx="8" fill="#ffffff" stroke="#cbd5e1" />
            <text x="993" y="314" textAnchor="middle" fill="#0f172a" fontSize="14" fontWeight="600">
              Grafana (:3000)
            </text>
            <text x="993" y="336" textAnchor="middle" fill="#475569" fontSize="13">
              Secondary SQL dashboards
            </text>

            {/* Arrows */}
            <line
              x1="168"
              y1="100"
              x2="202"
              y2="100"
              stroke="#0f766e"
              strokeWidth="1.8"
              markerEnd="url(#arrow-teal)"
            />
            <path
              d="M 364 88 L 382 88 L 382 72 L 398 72"
              fill="none"
              stroke="#0f766e"
              strokeWidth="1.8"
              markerEnd="url(#arrow-teal)"
            />
            <path
              d="M 364 114 L 382 114 L 382 150 L 398 150"
              fill="none"
              stroke="#0f766e"
              strokeWidth="1.8"
              markerEnd="url(#arrow-teal)"
            />
            <path
              d="M 530 72 L 574 72 L 574 146 L 606 146"
              fill="none"
              stroke="#0f766e"
              strokeWidth="1.8"
              markerEnd="url(#arrow-teal)"
            />
            <path
              d="M 530 150 L 566 150 L 566 174 L 606 174"
              fill="none"
              stroke="#0f766e"
              strokeWidth="1.8"
              markerEnd="url(#arrow-teal)"
            />
            <line
              x1="268"
              y1="310"
              x2="314"
              y2="310"
              stroke="#475569"
              strokeWidth="1.6"
              strokeDasharray="4 3"
              markerEnd="url(#arrow-slate)"
            />
            <path
              d="M 210 274 L 210 256 L 574 256 L 574 206 L 606 206"
              fill="none"
              stroke="#475569"
              strokeWidth="1.8"
              markerEnd="url(#arrow-slate)"
            />
            <path
              d="M 530 310 L 574 310 L 574 242 L 606 242"
              fill="none"
              stroke="#475569"
              strokeWidth="1.8"
              markerEnd="url(#arrow-slate)"
            />
            {/* DB <-> analyzer */}
            <path
              d="M 824 140 L 854 140 L 854 86 L 884 86"
              fill="none"
              stroke="#0f766e"
              strokeWidth="1.8"
              markerEnd="url(#arrow-teal)"
              markerStart="url(#arrow-teal)"
            />
            {/* DB -> Web UI */}
            <line
              x1="824"
              y1="216"
              x2="884"
              y2="216"
              stroke="#0f766e"
              strokeWidth="2"
              markerEnd="url(#arrow-teal)"
            />
            {/* DB -> Grafana */}
            <path
              d="M 824 256 L 854 256 L 854 322 L 884 322"
              fill="none"
              stroke="#475569"
              strokeWidth="1.6"
              markerEnd="url(#arrow-slate)"
            />
          </svg>
        </div>
      </section>

      {/* Four short steps */}
      <section aria-label="Method in four steps" className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {methodSteps.map((item) => (
          <article
            key={item.step}
            className="flex flex-col justify-between rounded-lg border border-slate-200 bg-white p-4 sm:p-6"
          >
            <div>
              <span className="inline-block rounded border border-teal-200 bg-teal-50 px-2.5 py-0.5 text-[13px] font-semibold text-teal-800">
                {item.step}
              </span>
              <h3 className="mt-2.5 text-[17px] font-semibold text-slate-900">{item.title}</h3>
              <p className="mt-2 text-[15px] leading-relaxed text-slate-700">{item.body}</p>
            </div>
            <div className="mt-4 rounded-md border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-[13px] text-slate-800">
              {item.formula}
            </div>
          </article>
        ))}
      </section>

      {/* Config & Honest Limits */}
      <section className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6 lg:col-span-7">
          <h3 className="text-[16px] font-semibold text-slate-900">
            Configured parameters (config/params.yaml)
          </h3>
          {syn && live ? (
            <div className="mt-3 overflow-x-auto">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-slate-200 text-slate-600">
                    <th scope="col" className="py-2 pr-3 font-medium">
                      Parameter
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Synthetic ({syn.interval_s} s)
                    </th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">
                      Live ({live.interval_s} s)
                    </th>
                    <th scope="col" className="py-2 font-medium">
                      Role
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  <tr>
                    <td className="py-2 pr-3 font-mono text-slate-900">window / horizon</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {syn.window} / {syn.horizon}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {live.window} / {live.horizon}
                    </td>
                    <td className="py-2 text-slate-700">Trend fit window &amp; max forecast ahead</td>
                  </tr>
                  <tr>
                    <td className="py-2 pr-3 font-mono text-slate-900">warn_confirm / clear</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {syn.warn_confirm} / {syn.warn_clear}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {live.warn_confirm} / {live.warn_clear}
                    </td>
                    <td className="py-2 text-slate-700">Consecutive samples to raise or clear</td>
                  </tr>
                  <tr>
                    <td className="py-2 pr-3 font-mono text-slate-900">phi / min_util</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {syn.phi} / {syn.min_util.toFixed(2)}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {live.phi} / {live.min_util.toFixed(2)}
                    </td>
                    <td className="py-2 text-slate-700">Trend damping &amp; minimum util gate</td>
                  </tr>
                  <tr>
                    <td className="py-2 pr-3 font-mono text-slate-900">anomaly_z / confirm</td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {syn.anomaly_z.toFixed(1)} / {syn.anomaly_confirm}
                    </td>
                    <td className="py-2 pr-3 text-right font-mono tabular-nums">
                      {live.anomaly_z.toFixed(1)} / {live.anomaly_confirm}
                    </td>
                    <td className="py-2 text-slate-700">Robust residual z-score threshold</td>
                  </tr>
                </tbody>
              </table>
            </div>
          ) : (
            <p className="mt-3 text-[14px] text-slate-600">
              Parameters are loaded at runtime from <span className="font-mono">/api/params</span>.
            </p>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4 sm:p-6 lg:col-span-5">
          <h3 className="text-[16px] font-semibold text-slate-900">Known scope &amp; limits</h3>
          <ul className="mt-3 space-y-2 text-[14px] leading-relaxed text-slate-700">
            <li>
              <strong className="font-medium text-slate-900">Generated evaluation data:</strong>{' '}
              Synthetic traffic has a regular weekday/weekend profile and clean 14-day history.
            </li>
            <li>
              <strong className="font-medium text-slate-900">Single shaped link:</strong> Virtual
              node tests one 10 Mbps interface under scripted iperf3 ramps; real networks carry
              correlated cross-traffic.
            </li>
            <li>
              <strong className="font-medium text-slate-900">Sudden steps:</strong> No causal model
              predicts an unannounced step jump before it arrives; confirmation adds a deliberate
              2–3 sample lag.
            </li>
          </ul>
        </div>
      </section>
    </div>
  );
}

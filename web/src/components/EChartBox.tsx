import { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
import type { ECharts, EChartsOption } from 'echarts';

interface EChartBoxProps {
  option: EChartsOption;
  className?: string;
  ariaLabel: string;
  resetKey?: string;
}

export function EChartBox({
  option,
  className = 'h-[400px] w-full',
  ariaLabel,
  resetKey,
}: EChartBoxProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<ECharts | null>(null);
  const prevResetKeyRef = useRef<string | undefined>(resetKey);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    // Skip canvas setup when running inside environments without 2D canvas support (e.g. JSDOM)
    try {
      const probe = document.createElement('canvas');
      if (!probe.getContext || !probe.getContext('2d')) {
        return;
      }
    } catch {
      return;
    }

    let chart: ECharts | null = null;
    try {
      chart = echarts.init(el, undefined, { renderer: 'canvas' });
      chartRef.current = chart;
    } catch {
      return;
    }

    const observer =
      typeof ResizeObserver !== 'undefined'
        ? new ResizeObserver(() => {
            chart?.resize();
          })
        : null;
    observer?.observe(el);

    const onWindowResize = () => chart?.resize();
    window.addEventListener('resize', onWindowResize);

    return () => {
      window.removeEventListener('resize', onWindowResize);
      observer?.disconnect();
      chart?.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    if (!chartRef.current) return;
    const shouldResetAll = prevResetKeyRef.current !== resetKey;
    prevResetKeyRef.current = resetKey;
    chartRef.current.setOption(
      option,
      shouldResetAll
        ? { notMerge: true, lazyUpdate: true }
        : { replaceMerge: ['series'], lazyUpdate: true },
    );
  }, [option, resetKey]);

  return <div ref={containerRef} className={className} role="img" aria-label={ariaLabel} />;
}

export type TabId = 'replay' | 'live' | 'evaluation' | 'how';

export interface ReplayStatus {
  running: boolean;
  run_id: string | null;
  scenario: string | null;
  seed: number | null;
  speed: number | null;
  error: string | null;
}

export interface HealthResponse {
  status: string;
  db: 'ok' | 'unavailable';
  replay: ReplayStatus;
}

export interface RunSummary {
  run_id: string;
  source: 'synthetic' | 'live';
  seed: number | null;
  replay_start: string | null;
  started_at: string;
  link_id: string;
  capacity_bps: number;
  interval_s: number;
  sample_count: number;
  latest_time: string | null;
}

export interface RunsResponse {
  runs: RunSummary[];
}

export interface SamplePoint {
  time: string;
  util: number;
  bps: number;
}

export interface ForecastPoint {
  horizon: number;
  target_time: string;
  util_pred: number;
  util_low: number;
  util_high: number;
}

export interface ForecastCurve {
  made_at: string;
  points: ForecastPoint[];
}

export interface LabelInterval {
  kind: string;
  start_time: string;
  end_time: string;
}

export interface SeriesResponse {
  run_id: string;
  link_id: string;
  source: 'synthetic' | 'live';
  synthetic: boolean;
  capacity_bps: number;
  interval_s: number;
  sat_threshold: number;
  replay_start: string | null;
  samples: SamplePoint[];
  forecasts: Record<string, ForecastCurve>;
  labels: LabelInterval[];
}

export interface AlertRecord {
  run_id: string;
  link_id: string;
  method: string;
  kind: string;
  raised_at: string;
  cleared_at: string | null;
  eta: string | null;
  value: number;
  detail: Record<string, unknown>;
}

export interface AlertsResponse {
  run_id: string;
  alerts: AlertRecord[];
  by_method: Record<string, AlertRecord[]>;
}

export interface TalkerRecord {
  src_host: string;
  dst_host: string;
  proto: number | null;
  dst_port: number | null;
  octets: number;
  packets: number;
  share: number;
}

export interface TalkersResponse {
  run_id: string;
  window_minutes: number;
  as_of: string | null;
  talkers: TalkerRecord[];
}

export interface EvalRow {
  method: string;
  metric: string;
  scope: string;
  value: number | null;
}

export interface EvalResponse {
  synthetic: boolean;
  rows: EvalRow[];
}

export interface ReplayResetResponse {
  reset: boolean;
  run_id: string;
  running: boolean;
}

export interface ParamsConfig {
  interval_s: number;
  window: number;
  horizon: number;
  level_window: number;
  phi: number;
  warn_confirm: number;
  warn_clear: number;
  min_util: number;
  anomaly_z: number;
  anomaly_confirm: number;
  mad_floor: number;
  forecast_horizons: number[];
}

export interface ParamsResponse {
  synthetic: ParamsConfig;
  live: ParamsConfig;
}

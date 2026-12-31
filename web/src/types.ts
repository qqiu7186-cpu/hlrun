export type FailureMap = Record<string, number>;

export interface MetricsSummary {
  run_id: string;
  policy_version: string;
  score_mean: number | null;
  score_std: number | null;
  score_worst: number | null;
  score_best?: number | null;
  success_rate: number | null;
  timeout_rate: number | null;
  failure_reasons: FailureMap;
  complexity_score?: number | null;
  tests_passed: boolean | null;
  kpis?: Record<string, number>;
  fitness?: number | null;
}

export interface EpisodeEvent {
  step: number;
  type: string;
  ball_x?: number;
  ball_y?: number;
  paddle_x?: number;
}

export interface EpisodeBrief {
  seed: number;
  score: number;
  termination_reason: string;
  success: boolean;
  bricks_cleared: number;
  steps: number;
  direction_flips?: number;
  events?: EpisodeEvent[];
}

export interface Proposal {
  diagnosis?: string;
  hypothesis?: string;
  expected_metric?: string;
  change_type?: string;
  signature?: string;
  changed_files?: string[];
  rollback_commit?: string;
  cost_usd?: number;
  feedback?: string;
}

export interface RunRow {
  run_id: string;
  parent_run_id?: string | null;
  policy_version: string;
  git_commit: string;
  diff_identifier?: string;
  change_type: string;
  status: string;
  accepted: boolean;
  split: string;
  seeds: number[];
  score_mean: number | null;
  score_std: number | null;
  score_worst: number | null;
  score_best?: number | null;
  success_rate: number | null;
  timeout_rate: number | null;
  tests_passed: boolean | null;
  failure_reasons: FailureMap;
  complexity_score: number | null;
  loc: number | null;
  diagnosis: string;
  hypothesis: string;
  rejection_reason: string | null;
  created_at: string;
  cost_usd?: number;
  signature: string;
  proposal: Proposal;
  kpis?: Record<string, number>;
  fitness?: number | null;
  constraint_violations?: string[];
  episodes?: EpisodeBrief[];
}

export interface Job {
  job_id: string;
  type: string;
  label: string;
  experiment_id: string | null;
  status: 'queued' | 'running' | 'cancelling' | 'succeeded' | 'failed' | 'cancelled' | 'interrupted' | string;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  duration_sec?: number | null;
  resumable?: boolean;
  cancel_requested?: boolean;
  params_public: Record<string, any>;
  progress: {
    percent?: number;
    stage?: string;
    message?: string;
    iteration?: number;
    max_iterations?: number;
    seeds_completed?: number;
    seeds_total?: number;
    champion_version?: string;
  };
  log_lines: string[];
  decisions: Array<{
    iteration: number;
    accepted: boolean;
    version_tag?: string | null;
    champion_version?: string;
    reason?: string;
    branches: Array<Record<string, any>>;
  }>;
  result: Record<string, any> | null;
  error: string | null;
  message?: string;
  resumed_from?: string;
}

export interface HoldoutSummary {
  score_mean: number | null;
  score_std: number | null;
  score_worst: number | null;
  success_rate: number | null;
  timeout_rate: number | null;
  failure_reasons: FailureMap;
}

export interface TaskSpecInfo {
  task_name?: string;
  domain_prompt?: string;
  fitness_metric?: string;
  direction?: 'maximize' | 'minimize' | string;
  success_min_return?: number | null;
  min_improvement_pct?: number | null;
  kpi_labels?: Record<string, string>;
  template?: string;
}

export interface ExperimentSummary {
  experiment_id: string;
  environment: string;
  task_spec?: TaskSpecInfo;
  created_at: string;
  champion_version: string;
  champion: MetricsSummary | null;
  baseline: MetricsSummary | null;
  operator_holdout_champion: HoldoutSummary | null;
  accepted_count: number;
  rejected_count: number;
  run_count: number;
  total_environment_steps: number;
  max_environment_steps: number | null;
  budget_ratio: number | null;
  total_api_cost_usd: number;
  max_api_cost_usd: number | null;
  sandbox_backend: string;
  sandbox_image?: string;
  dev_seeds: number[];
  holdout_count: number;
  active_jobs: Array<{ job_id: string; status: string; type: string; progress: Job['progress'] }>;
  busy: boolean;
}

export interface SystemInfo {
  ok: boolean;
  version: string;
  platform: string;
  root: string;
  python: string;
  web_static_built: boolean;
  docker_available: boolean;
  scheduler: { max_concurrent: number; active: number; queued: number };
}

export interface OverviewData {
  system: SystemInfo;
  totals: {
    experiments: number;
    active_jobs: number;
    queued_jobs: number;
    total_accepted_versions: number;
    total_env_steps: number;
    best_improvement: number;
  };
  experiments: ExperimentSummary[];
  recent_jobs: Job[];
}

export interface ExperimentDetail {
  summary: ExperimentSummary;
  manifest: Record<string, any>;
  runs: RunRow[];
  lineage: Array<{ parent_run_id: string; child_run_id: string; relation: string }>;
  operator_holdout: Record<string, HoldoutSummary>;
  jobs: Job[];
  champion_version: string;
  git_log: string;
}

export interface VersionDetail {
  version: RunRow | null;
  experiment: Record<string, any>;
  parent?: MetricsSummary | null;
  diff: string;
  diff_stat: string;
  files: Record<string, string>;
  holdout?: HoldoutSummary | null;
}

export interface CompareDetail {
  a: Record<string, any>;
  b: Record<string, any>;
  delta_b_minus_a: Record<string, number>;
  complexity_delta: number;
  diff_stat: string;
  diff: string;
  per_seed: Array<{
    seed: number;
    score_a: number | null;
    score_b: number | null;
    delta: number | null;
    reason_a: string | null;
    reason_b: string | null;
    steps_a: number | null;
    steps_b: number | null;
  }>;
}

export interface TrajectoryFrame {
  [key: string]: any;
  step: number;
  score: number;
  ball?: [number, number];
  paddle?: number;
  bricks?: number[];
  torso?: [number, number, number];
  segs?: number[][];
  dist?: number;
}

export interface Trajectory {
  seed: number;
  environment: string;
  view_kind?: string;
  model_name?: string;
  target_distance?: number;
  width: number;
  height: number;
  paddle_width?: number;
  paddle_height?: number;
  paddle_y?: number;
  ball_radius?: number;
  initial_bricks?: Array<{ x: number; y: number; w: number; h: number; row: number }>;
  frames: TrajectoryFrame[];
  termination_reason: string;
  score: number;
}

export interface TemplateData {
  files: Record<string, string>;
  defaults: Record<string, any>;
  physics: Record<string, number>;
}

export interface JobEvent {
  seq: number;
  ts: string;
  type: string;
  [key: string]: any;
}

export function fmt(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return Number(v).toFixed(digits);
}

export function fmtSigned(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return (v >= 0 ? '+' : '') + Number(v).toFixed(digits);
}

export function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  return `${Math.round(v * 100)}%`;
}

export function fmtCompact(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—';
  if (v >= 1_000_000) return `${(v / 1_000_000).toFixed(2)}M`;
  if (v >= 1_000) return `${(v / 1_000).toFixed(1)}k`;
  return String(v);
}

export const REASON_LABELS: Record<string, string> = {
  missed_ball: '漏球',
  timeout: '超时未通关',
  cleared: '通关清台',
  policy_error: '策略异常',
  unit_test_failed: '测试未通过',
  sandbox_error: '沙盒异常',
  cancelled: '已取消',
  fallen: '摔倒倾覆',
  insufficient_progress: '推进不足',
  target_reached: '达标通关',
  early_termination: '提前终止',
  time_limit: '到达时间上限',
  time_limit_success: '存活满时限',
  target_return_reached: '回报达标',
  return_below_target: '回报未达标',
  deadline_misses: '交付逾期',
};

export function reasonLabel(r?: string | null): string {
  if (!r) return '—';
  return REASON_LABELS[r] || r;
}

export function reasonClass(r?: string | null): string {
  if (r === 'cleared' || r === 'target_reached' || r === 'time_limit' || r === 'time_limit_success' || r === 'target_return_reached') return 'tag-green';
  if (r === 'missed_ball' || r === 'fallen' || r === 'early_termination' || r === 'return_below_target') return 'tag-red';
  if (r === 'timeout' || r === 'insufficient_progress') return 'tag-amber';
  return 'tag-slate';
}

export const CHANGE_LABELS: Record<string, string> = {
  baseline: '基线',
  structural: '结构改进',
  scalar: '参数调整',
  refactor: '重构简化',
  operator_eval: '手动评估',
};

export function changeLabel(c?: string): string {
  return CHANGE_LABELS[c || ''] || c || '—';
}

export const KPI_LABELS: Record<string, string> = {
  on_time_rate: '准时交付率',
  avg_tardiness: '平均延期',
  completed_jobs: '完工单数',
  setups: '换线次数',
  setup_cost: '换线成本',
  illegal_actions: '非法动作',
  fill_rate: '需求履约率',
  stockout_units: '缺货件数',
  holding_cost: '库存持有成本',
  episode_return: '单局回报',
  mean_reward: '平均每步奖励',
};

export function kpiLabel(key: string, custom?: Record<string, string>): string {
  return (custom && custom[key]) || KPI_LABELS[key] || key;
}

export function fmtKpi(key: string, v: number): string {
  if (key.includes('rate')) return `${(v * 100).toFixed(1)}%`;
  return Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : v.toFixed(1);
}

export function statusBadge(status: string): { label: string; cls: string } {
  switch (status) {
    case 'running':
      return { label: '运行中', cls: 'badge-blue' };
    case 'queued':
      return { label: '排队中', cls: 'badge-slate' };
    case 'cancelling':
      return { label: '取消中', cls: 'badge-amber' };
    case 'succeeded':
      return { label: '已完成', cls: 'badge-green' };
    case 'failed':
      return { label: '失败', cls: 'badge-red' };
    case 'cancelled':
      return { label: '已取消', cls: 'badge-amber' };
    case 'interrupted':
      return { label: '已中断·可恢复', cls: 'badge-purple' };
    default:
      return { label: status, cls: 'badge-slate' };
  }
}

export function reasonColorClass(r?: string | null): string {
  if (r === 'missed_ball') return 'text-red';
  if (r === 'timeout') return 'text-amber';
  if (r === 'cleared') return 'text-green';
  return '';
}

export function envLabel(env: string): string {
  if (env === 'breakout') return '2D 打砖块 (Breakout)';
  if (env === 'ant' || env === 'mujoco_ant') return '3D 四足 (MuJoCo Ant)';
  if (env === 'dispatch') return '工业排产 (dispatch)';
  if (env.startsWith('gym:')) return `Gymnasium · ${env.slice(4)}`;
  if (env.includes(':')) return `自定义插件 · ${env.split(':').pop()}`;
  return env;
}

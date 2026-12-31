import { RunRow } from '../types';
import { fmt, reasonLabel } from '../format';

export function ScoreCurve({
  runs,
  onSelectRun,
  selectedRunId,
}: {
  runs: RunRow[];
  onSelectRun?: (r: RunRow) => void;
  selectedRunId?: string;
}) {
  const pts = runs.filter((r) => r.score_mean !== null && r.split !== 'smoke');
  if (pts.length === 0) return <div className="empty-box">暂无已完成计分的评估数据</div>;

  const w = 760;
  const h = 290;
  const pl = 56;
  const pr = 22;
  const pt = 26;
  const pb = 44;
  const vals = pts.map((r) => Number(r.score_mean));
  const vmin = Math.min(0, Math.min(...vals));
  const vmax = Math.max(...vals) * 1.12 + 5;
  const span = Math.max(1, vmax - vmin);
  const pw = w - pl - pr;
  const ph = h - pt - pb;
  const x = (i: number) => pl + (pts.length === 1 ? pw / 2 : (i / (pts.length - 1)) * pw);
  const y = (v: number) => pt + ph - ((v - vmin) / span) * ph;

  const acceptedPoints = pts
    .map((r, i) => (r.accepted ? `${x(i).toFixed(1)},${y(Number(r.score_mean)).toFixed(1)}` : null))
    .filter(Boolean)
    .join(' ');

  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => vmin + span * f);

  return (
    <div>
      <svg viewBox={`0 0 ${w} ${h}`} width="100%" style={{ display: 'block' }} role="img" aria-label="版本得分曲线">
        {ticks.map((v, i) => (
          <g key={i}>
            <line x1={pl} y1={y(v)} x2={w - pr} y2={y(v)} stroke="#e9ecef" strokeDasharray={i === 0 ? '' : '3 4'} />
            <text x={pl - 8} y={y(v) + 4} textAnchor="end" fontSize="16" fill="#6c757d">
              {v.toFixed(0)}
            </text>
          </g>
        ))}
        {acceptedPoints && (
          <polyline points={acceptedPoints} fill="none" stroke="#0066cc" strokeWidth="2.6" strokeLinejoin="round" />
        )}
        {pts.map((r, i) => {
          const cx = x(i);
          const cy = y(Number(r.score_mean));
          const color = r.accepted ? '#0066cc' : '#dc2626';
          const selected = selectedRunId === r.run_id;
          return (
            <g key={r.run_id} style={{ cursor: onSelectRun ? 'pointer' : 'default' }} onClick={() => onSelectRun?.(r)}>
              <title>
                {`${r.policy_version} (${r.change_type})\n得分 ${r.score_mean} ± ${fmt(r.score_std)}\n状态：${r.accepted ? '采纳' : '未采纳'}\n失败：${JSON.stringify(r.failure_reasons)}\n点击选中此版本`}
              </title>
              {selected && <circle cx={cx} cy={cy} r={11} fill="none" stroke="#0066cc" strokeWidth="2" />}
              <circle cx={cx} cy={cy} r={r.accepted ? 5 : 4.5} fill={r.accepted ? color : '#ffffff'} stroke={color} strokeWidth="2" />
              {(r.accepted || pts.length <= 14) && (
                <text x={cx} y={h - 18} textAnchor="middle" fontSize="16" fill={r.accepted ? '#212529' : '#adb5bd'}>
                  {r.accepted ? r.policy_version : '✕'}
                </text>
              )}
            </g>
          );
        })}
        <text x={pl} y={15} fontSize="16" fill="#687078">
          实心连线 = 被采纳的 champion 链 · 空心红圈 = 被门禁拒绝/回滚的尝试（鼠标悬停看详情，点击选版本）
        </text>
      </svg>
      <div className="legend-row">
        <span><i className="dot dot-primary" /> 被采纳版本</span>
        <span><i className="dot dot-red" /> 拒绝 / 回滚版本</span>
        <span className="muted">共展示 {pts.length} 次 dev 评估</span>
      </div>
    </div>
  );
}

export function FailureBars({ reasons }: { reasons: Record<string, number> }) {
  const entries = Object.entries(reasons || {}).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...entries.map((e) => e[1]));
  if (!entries.length) {
    return <div className="text-green text-sm">当前版本无失败回合（全部通关或尚未产生失败分类）</div>;
  }
  const colors: Record<string, string> = { missed_ball: '#dc2626', timeout: '#d97706', fallen: '#dc2626', insufficient_progress: '#d97706' };
  return (
    <div className="space-y-sm">
      {entries.map(([k, v]) => (
        <div key={k}>
          <div className="bar-label">
            <span>{reasonLabel(k)} <code>{k}</code></span>
            <b>{v} 局</b>
          </div>
          <div className="progress-track slim">
            <div className="progress-fill" style={{ width: `${(v / max) * 100}%`, background: colors[k] || '#0066cc' }} />
          </div>
        </div>
      ))}
    </div>
  );
}

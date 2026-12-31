import { useEffect, useRef, useState } from 'react';
import { apiPost } from '../api';
import { Job } from '../types';
import { changeLabel, statusBadge } from '../format';
import { Ban, RotateCcw } from 'lucide-react';

export function JobProgressCard({
  job,
  onChanged,
  showLog = false,
}: {
  job: Job;
  onChanged?: () => void;
  showLog?: boolean;
}) {
  const [selected, setSelected] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);
  const termRef = useRef<HTMLDivElement>(null);
  const badge = statusBadge(job.status);
  const active = ['queued', 'running', 'cancelling'].includes(job.status);
  const pct = Math.min(100, Math.max(0, job.progress?.percent ?? 0));

  useEffect(() => {
    if (autoScroll && termRef.current) {
      termRef.current.scrollTop = termRef.current.scrollHeight;
    }
  }, [job.log_lines.length, autoScroll]);

  const doCancel = async () => {
    await apiPost(`/api/jobs/${job.job_id}/cancel`);
    onChanged?.();
  };
  const doResume = async () => {
    const nj = await apiPost<Job>(`/api/jobs/${job.job_id}/resume`);
    onChanged?.();
    window.alert(`已创建恢复任务：${nj.job_id}`);
  };

  return (
    <div className={`job-card ${active ? 'job-card-active' : ''}`}>
      <div className="flex-between wrap gap-sm mb-sm">
        <div className="flex-center wrap gap-xs">
          <span className={`badge ${badge.cls}`}>{badge.label}</span>
          <b>{job.label}</b>
          {job.experiment_id && (
            <a className="link-inline text-xs mono" href={`#/exp/${encodeURIComponent(job.experiment_id)}?tab=monitor`}>
              {job.experiment_id}
            </a>
          )}
        </div>
        <div className="flex-center gap-xs">
          <span className="muted text-xs mono">{job.job_id}</span>
          {active && (
            <button className="btn btn-danger-ghost btn-sm" onClick={doCancel} title="终止子进程并回滚到 champion">
              <Ban size={13} /> 取消
            </button>
          )}
          {!active && job.experiment_id && (
            <button className="btn btn-ghost btn-sm" onClick={doResume} title="在现有实验进度基础上继续执行剩余迭代">
              <RotateCcw size={13} /> 恢复/续跑
            </button>
          )}
        </div>
      </div>

      <div className="flex-between text-xs muted mb-xs">
        <span>{job.progress?.message || job.message || '—'}</span>
        <span className="mono">{pct.toFixed(0)}%</span>
      </div>
      <div className="progress-track">
        <div className={`progress-fill ${job.status === 'failed' ? 'bg-red' : ''}`} style={{ width: `${pct}%` }} />
      </div>

      <div className="job-meta-grid text-xs muted mt-xs">
        <span>类型 <code>{job.type}</code></span>
        <span>阶段 <code>{job.progress?.stage || '—'}</code></span>
        {job.progress?.seeds_total ? (
          <span>种子进度 <b>{job.progress.seeds_completed}/{job.progress.seeds_total}</b></span>
        ) : null}
        {job.duration_sec !== null && job.duration_sec !== undefined && <span>耗时 {job.duration_sec}s</span>}
        {job.created_at && <span>创建于 {job.created_at.replace('T', ' ')}</span>}
      </div>

      {job.error && <div className="error-box mt-sm text-xs">{job.error}</div>}

      {job.decisions && job.decisions.length > 0 && (
        <div className="decision-list mt-sm">
          {job.decisions.map((d, i) => (
            <div key={i} className={`decision-item ${d.accepted ? 'dec-ok' : 'dec-no'}`}>
              <div className="flex-between text-xs">
                <b>第 {d.iteration} 轮：{d.accepted ? `晋升 ${d.version_tag}` : '未晋升（已回滚）'}</b>
                <span className="muted">当前 champion: {d.champion_version}</span>
              </div>
              <div className="branch-pills mt-xs">
                {(d.branches || []).map((b, bi) => (
                  <span key={bi} className={`branch-pill ${b.accepted ? 'bp-ok' : 'bp-no'}`} title={b.reason}>
                    [{changeLabel(b.change_type)}] {b.signature} → {b.score_mean ?? '未评估'}
                  </span>
                ))}
              </div>
              {!d.accepted && d.reason && <div className="muted text-xs mt-xs">{String(d.reason).slice(0, 200)}</div>}
            </div>
          ))}
        </div>
      )}

      {showLog && (
        <div className="log-box-wrap mt-sm">
          <div className="flex-between mb-xs">
            <button className="btn btn-ghost btn-xs" onClick={() => setSelected((s) => !s)}>
              {selected ? '收起日志' : '展开实时日志'}
            </button>
            <label className="checkbox-inline text-xs muted">
              <input type="checkbox" checked={autoScroll} onChange={(e) => setAutoScroll(e.target.checked)} /> 自动滚到底部
            </label>
          </div>
          {selected && (
            <div className="log-terminal" ref={termRef}>
              {job.log_lines.length ? job.log_lines.join('\n') : '暂无日志输出…'}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

import { useEffect, useMemo, useState } from 'react';
import { apiGet, apiPost } from '../api';
import { Job, SystemInfo } from '../types';
import { statusBadge } from '../format';
import { navigate } from '../router';
import { useStore } from '../store';
import { Ban, RotateCcw } from 'lucide-react';

export function JobsPage({ initialJobId }: { initialJobId?: string }) {
  const { jobsRevision } = useStore();
  const [jobs, setJobs] = useState<Job[]>([]);
  const [system, setSystem] = useState<SystemInfo | null>(null);
  const [filter, setFilter] = useState<'all' | 'active' | 'done' | 'bad'>('all');
  const [selectedId, setSelectedId] = useState<string | undefined>(initialJobId);

  useEffect(() => { if (initialJobId) setSelectedId(initialJobId); }, [initialJobId]);

  useEffect(() => {
    let alive = true;
    apiGet<{ jobs: Job[] }>('/api/jobs').then((d) => { if (alive) setJobs(d.jobs); });
    apiGet<SystemInfo>('/api/system').then((d) => { if (alive) setSystem(d); }).catch(() => undefined);
    return () => { alive = false; };
  }, [jobsRevision]);

  const filtered = useMemo(() => {
    return jobs.filter((j) => {
      if (filter === 'active') return ['queued', 'running', 'cancelling'].includes(j.status);
      if (filter === 'done') return j.status === 'succeeded';
      if (filter === 'bad') return ['failed', 'cancelled', 'interrupted'].includes(j.status);
      return true;
    });
  }, [jobs, filter]);

  useEffect(() => {
    if (!selectedId && jobs.length) setSelectedId(jobs[0].job_id);
  }, [jobs, selectedId]);

  const selected = jobs.find((j) => j.job_id === selectedId);

  return (
    <div>
      <div className="flex-between wrap gap-sm mb-md">
        <div>
          <h1 className="page-title mb-0">任务队列与调度监控</h1>
          <p className="muted text-xs mb-0">
            调度器并发上限 {system?.scheduler.max_concurrent ?? 2} · 当前运行 {system?.scheduler.active ?? 0} · 排队 {system?.scheduler.queued ?? 0} · 同一实验自动串行执行
          </p>
        </div>
        <div className="seg-group">
          <button className={`seg-btn ${filter === 'all' ? 'active' : ''}`} onClick={() => setFilter('all')}>全部 ({jobs.length})</button>
          <button className={`seg-btn ${filter === 'active' ? 'active' : ''}`} onClick={() => setFilter('active')}>活动</button>
          <button className={`seg-btn ${filter === 'done' ? 'active' : ''}`} onClick={() => setFilter('done')}>完成</button>
          <button className={`seg-btn ${filter === 'bad' ? 'active' : ''}`} onClick={() => setFilter('bad')}>异常/取消</button>
        </div>
      </div>

      <div className="jobs-split">
        <div className="jobs-list-col">
          {filtered.length === 0 && <div className="panel muted text-sm">没有匹配的任务。</div>}
          {filtered.map((j) => {
            const b = statusBadge(j.status);
            const isSel = selected?.job_id === j.job_id;
            return (
              <div key={j.job_id} className={`job-list-item ${isSel ? 'selected' : ''}`} onClick={() => setSelectedId(j.job_id)}>
                <div className="flex-between gap-xs mb-xs">
                  <span className={`badge ${b.cls}`}>{b.label}</span>
                  <span className="muted text-xs mono">{(j.progress?.percent || 0).toFixed(0)}%</span>
                </div>
                <div className="job-list-title">{j.label}</div>
                <div className="text-xs muted mono mt-xs">{j.job_id}</div>
                <div className="text-xs muted mt-xs truncate">{j.progress?.message || j.message}</div>
              </div>
            );
          })}
        </div>

        <div className="jobs-detail-col">
          {selected ? (
            <div className="panel">
              <div className="flex-between wrap gap-xs mb-sm">
                <div>
                  <h3 className="panel-title mb-xs">{selected.label}</h3>
                  <div className="muted text-xs mono">{selected.job_id}</div>
                </div>
                <div className="flex-center gap-xs">
                  {['queued', 'running', 'cancelling'].includes(selected.status) ? (
                    <button className="btn btn-danger-ghost btn-sm" onClick={async () => { await apiPost(`/api/jobs/${selected.job_id}/cancel`); }}><Ban size={14} /> 取消任务</button>
                  ) : selected.experiment_id ? (
                    <button className="btn btn-ghost btn-sm" onClick={async () => { const nj = await apiPost<Job>(`/api/jobs/${selected.job_id}/resume`); setSelectedId(nj.job_id); }}><RotateCcw size={14} /> 恢复 / 续跑</button>
                  ) : null}
                </div>
              </div>
              {selected.experiment_id && (
                <div className="mb-sm text-sm">
                  所属实验：<a className="link-inline" onClick={() => navigate(`/exp/${selected.experiment_id}`)}>{selected.experiment_id}</a>
                </div>
              )}
              <div className="flex-between text-xs muted mb-xs">
                <span>{selected.progress?.message || selected.message}</span>
                <span>{(selected.progress?.percent || 0).toFixed(0)}%</span>
              </div>
              <div className="progress-track mb-md"><div className="progress-fill" style={{ width: `${Math.min(100, selected.progress?.percent || 0)}%` }} /></div>
              {selected.error && <div className="error-box mb-md text-xs">{selected.error}</div>}

              {selected.decisions?.length > 0 && (
                <div className="mb-md">
                  <div className="text-xs muted mb-xs">门禁决策记录</div>
                  {selected.decisions.map((d, i) => (
                    <div key={i} className="decision-item mb-xs">
                      <div className="text-xs">第 {d.iteration} 轮 · {d.accepted ? `✔ 晋升 ${d.version_tag}` : '✘ 拒绝并回滚'} · 当前 champion {d.champion_version}</div>
                    </div>
                  ))}
                </div>
              )}

              <div className="flex-between mb-xs">
                <span className="text-xs muted">实时执行日志（平台结构化事件摘要）</span>
                <span className="muted text-xs">{selected.log_lines?.length || 0} 行</span>
              </div>
              <LogTerminal lines={selected.log_lines || []} />
            </div>
          ) : (
            <div className="panel muted">选择左侧任意任务查看实时日志与进度。</div>
          )}
        </div>
      </div>
    </div>
  );
}

export function LogTerminal({ lines }: { lines: string[] }) {
  return (
    <div className="log-terminal log-terminal-tall">
      {lines.length ? lines.join('\n') : '等待任务输出事件…'}
    </div>
  );
}

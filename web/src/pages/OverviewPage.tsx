import { useEffect, useMemo, useState } from 'react';
import { apiGet } from '../api';
import { OverviewData } from '../types';
import { fmt, fmtCompact, fmtSigned, statusBadge, envLabel } from '../format';
import { navigate } from '../router';
import { useStore } from '../store';
import { JobProgressCard } from '../components/JobPanel';
import { ArrowUpRight, Plus, Search } from 'lucide-react';

export function OverviewPage() {
  const { dataRevision, jobsRevision, sseConnected } = useStore();
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [envFilter, setEnvFilter] = useState<string>('all');

  useEffect(() => {
    let alive = true;
    apiGet<OverviewData>('/api/overview')
      .then((d) => { if (alive) { setData(d); setError(null); } })
      .catch((e) => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [dataRevision, jobsRevision]);

  useEffect(() => {
    if (sseConnected) return;
    const t = window.setInterval(() => {
      apiGet<OverviewData>('/api/overview').then(setData).catch(() => undefined);
    }, 5000);
    return () => clearInterval(t);
  }, [sseConnected]);

  const filtered = useMemo(() => {
    const list = data?.experiments || [];
    return list.filter((e) => {
      if (envFilter !== 'all' && (envFilter === 'gym' ? !e.environment.startsWith('gym:') : e.environment !== envFilter)) return false;
      if (query.trim() && !e.experiment_id.toLowerCase().includes(query.trim().toLowerCase())) return false;
      return true;
    });
  }, [data, query, envFilter]);

  const totals = data?.totals;
  const activeJobs = (data?.recent_jobs || []).filter((j) => ['queued', 'running', 'cancelling'].includes(j.status));

  return (
    <div>
      <div className="page-head">
        <div>
          <h1 className="page-title">实验</h1>
          <p className="page-subtitle">管理和对比启发式策略系统（HS）的进化实验、版本准入与失败回放。</p>
        </div>
        <div className="flex-center gap-sm">
          <button className="btn btn-ghost" onClick={() => navigate('/jobs')}>任务队列</button>
          <button className="btn btn-primary" onClick={() => navigate('/new')}>
            <Plus size={16} /> 新建实验
          </button>
        </div>
      </div>

      {error && <div className="error-box mb-md">{error}</div>}

      {/* 一条统一指标条，而不是四张相同的 KPI 卡片 */}
      <div className="metric-strip" aria-label="实验汇总指标">
        <div className="metric-strip-item">
          <span className="metric-label">实验总数</span>
          <div className="metric-value-row">
            <span className="metric-big">{totals?.experiments ?? '—'}</span>
            <span className="metric-note">个项目</span>
          </div>
          <span className="metric-sub">当前本地工作区（{data?.system.root}）</span>
        </div>
        <div className="metric-strip-item">
          <span className="metric-label">运行 / 排队任务</span>
          <div className="metric-value-row">
            <span className="metric-big">{totals ? `${totals.active_jobs}` : '—'}</span>
            <span className="metric-divider">/</span>
            <span className="metric-secondary-num">{totals?.queued_jobs ?? 0}</span>
          </div>
          <span className="metric-sub">调度器并发上限 {data?.system.scheduler.max_concurrent ?? 2}</span>
        </div>
        <div className="metric-strip-item">
          <span className="metric-label">累计采纳版本</span>
          <div className="metric-value-row">
            <span className="metric-big">{totals?.total_accepted_versions ?? '—'}</span>
            <span className="metric-note">个已准入版本</span>
          </div>
          <span className="metric-sub">失败与回滚候选同样完整留档</span>
        </div>
        <div className="metric-strip-item">
          <span className="metric-label">累计环境步数</span>
          <div className="metric-value-row">
            <span className="metric-big">{fmtCompact(totals?.total_env_steps)}</span>
          </div>
          <span className="metric-sub">含沙盒评估、留出集与探针消耗</span>
        </div>
      </div>

      {activeJobs.length > 0 && (
        <section className="section-block">
          <div className="section-head-clean">
            <h2 className="section-title">进行中的任务 <span className="section-count">{activeJobs.length}</span></h2>
            <button className="link-btn" onClick={() => navigate('/jobs')}>查看全部任务</button>
          </div>
          <div className="space-y-sm">
            {activeJobs.map((j) => <JobProgressCard key={j.job_id} job={j} />)}
          </div>
        </section>
      )}

      <section className="section-block">
        <div className="section-head-clean">
          <h2 className="section-title">实验列表 <span className="section-count">{filtered.length}</span></h2>
          <div className="flex-center gap-sm wrap">
            <div className="seg-group">
              <button className={`seg-btn ${envFilter === 'all' ? 'active' : ''}`} onClick={() => setEnvFilter('all')}>全部环境</button>
              <button className={`seg-btn ${envFilter === 'gym' ? 'active' : ''}`} onClick={() => setEnvFilter('gym')}>Gymnasium</button>
              <button className={`seg-btn ${envFilter === 'dispatch' ? 'active' : ''}`} onClick={() => setEnvFilter('dispatch')}>工业排产</button>
              <button className={`seg-btn ${envFilter === 'breakout' ? 'active' : ''}`} onClick={() => setEnvFilter('breakout')}>2D 打砖块</button>
              <button className={`seg-btn ${envFilter === 'ant' ? 'active' : ''}`} onClick={() => setEnvFilter('ant')}>3D 四足</button>
            </div>
            <div className="search-box">
              <Search size={14} className="search-icon" />
              <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="搜索实验名称…" aria-label="搜索实验名称" />
            </div>
          </div>
        </div>

        <div className="panel table-panel">
          <div className="table-wrap">
            <table className="data-table experiment-table">
              <thead>
                <tr>
                  <th>实验名称</th>
                  <th>环境 / 沙盒</th>
                  <th>Champion</th>
                  <th className="num-col">当前均分</th>
                  <th className="num-col">成功率</th>
                  <th className="num-col">采纳 / 拒绝</th>
                  <th>状态</th>
                  <th className="actions-col">操作</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((e) => {
                  const delta = (e.champion?.score_mean ?? 0) - (e.baseline?.score_mean ?? 0);
                  const b = e.busy ? { label: '有任务运行', cls: 'badge-blue' } : statusBadge('succeeded');
                  return (
                    <tr key={e.experiment_id}>
                      <td>
                        <button className="table-primary-link" onClick={() => navigate(`/exp/${e.experiment_id}`)}>
                          {e.experiment_id}
                        </button>
                        <div className="cell-sub">创建于 {(e.created_at || '').replace('T', ' ').slice(0, 16)}</div>
                      </td>
                      <td>
                        <div className="text-ink">{envLabel(e.environment)}</div>
                        <div className="cell-sub">{e.sandbox_backend} 沙盒</div>
                      </td>
                      <td><span className="mono font-semibold text-ink">{e.champion_version}</span></td>
                      <td className="num-col">
                        <div className="metric-inline">
                          <span className="cell-strong-num">{fmt(e.champion?.score_mean)}</span>
                          <span className={`delta-tag ${delta >= 0 ? 'delta-up' : 'delta-down'}`} title="相对初始基线 v1 的变化">
                            {fmtSigned(delta)}
                          </span>
                        </div>
                      </td>
                      <td className="num-col mono">{fmt(e.champion?.success_rate !== null && e.champion?.success_rate !== undefined ? e.champion.success_rate * 100 : undefined, 0)}%</td>
                      <td className="num-col mono">{e.accepted_count} / {e.rejected_count}</td>
                      <td>{e.busy ? <span className="badge badge-blue">{b.label}</span> : <span className="muted">空闲</span>}</td>
                      <td className="actions-col">
                        <div className="row-actions">
                          <button className="link-btn" onClick={() => navigate(`/exp/${e.experiment_id}`)}>详情</button>
                          <button className="link-btn" onClick={() => navigate(`/exp/${e.experiment_id}?tab=replay`)}>回放</button>
                          <button className="link-btn" onClick={() => navigate(`/exp/${e.experiment_id}?tab=monitor`)}>继续进化</button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
                {filtered.length === 0 && (
                  <tr><td colSpan={8} className="empty-cell">没有匹配的实验。调整筛选条件或点击右上角「新建实验」。</td></tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <div className="footnote-bar">
        <span>调度器：最多 {data?.system.scheduler.max_concurrent ?? 2} 个实验并发执行；同一实验的任务按提交顺序串行。</span>
        <a className="link-btn" href="#/jobs">打开任务调度视图 <ArrowUpRight size={12} /></a>
      </div>
    </div>
  );
}

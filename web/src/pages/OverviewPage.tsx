import { useEffect, useState } from 'react';
import { apiGet } from '../api';
import { ExperimentSummary, OverviewData } from '../types';
import { fmt, fmtCompact, fmtSigned, statusBadge } from '../format';
import { navigate } from '../router';
import { useStore } from '../store';
import { JobProgressCard } from '../components/JobPanel';
import { Activity, Beaker, CheckCircle2, GitBranch, Plus, Sparkles, TrendingUp } from 'lucide-react';

function ExperimentCard({ exp }: { exp: ExperimentSummary }) {
  const champ = exp.champion;
  const base = exp.baseline;
  const delta = (champ?.score_mean ?? 0) - (base?.score_mean ?? 0);
  const activeJob = exp.active_jobs[0];
  return (
    <div className={`exp-card ${exp.busy ? 'exp-card-busy' : ''}`} onClick={() => navigate(`/exp/${exp.experiment_id}`)}>
      <div className="flex-between wrap gap-xs mb-sm">
        <h3 className="exp-card-title">{exp.experiment_id}</h3>
        <div className="flex-center gap-xs">
          <span className="tag tag-slate">{exp.sandbox_backend}</span>
          <span className="tag tag-blue mono">{exp.champion_version}</span>
        </div>
      </div>
      {exp.busy && activeJob && (
        <div className="busy-strip">
          <span className="pulse-dot" /> {activeJob.progress?.message || '后台任务运行中…'}
        </div>
      )}
      <div className="score-compare-row">
        <div>
          <div className="metric-caption">{exp.environment === 'ant' ? 'Champion 前进距离得分' : 'Champion dev 均分'}</div>
          <div className="big-score">{fmt(champ?.score_mean, 1)}</div>
        </div>
        <div className="text-right">
          <span className={`tag ${delta >= 0 ? 'tag-green' : 'tag-red'}`}>vs 基线 {fmtSigned(delta)}</span>
          <div className="muted text-xs mt-xs">基线 {fmt(base?.score_mean)} · 方差 {fmt(champ?.score_std)}</div>
        </div>
      </div>
      <div className="dual-bar-wrap">
        <div className="dual-bar-line"><span>基线 v1</span><div className="progress-track slim"><div className="progress-fill bg-slate" style={{ width: `${Math.min(100, ((base?.score_mean || 0) / Math.max(1, (champ?.score_mean || 0) * 1.25)) * 100)}%` }} /></div></div>
        <div className="dual-bar-line"><span>当前版本</span><div className="progress-track slim"><div className="progress-fill" style={{ width: `${Math.min(100, ((champ?.score_mean || 0) / Math.max(1, (champ?.score_mean || 0) * 1.25)) * 100)}%` }} /></div></div>
      </div>
      <div className="exp-meta-row text-xs">
        <span>成功率 <b>{fmt(champ?.success_rate !== null && champ?.success_rate !== undefined ? champ.success_rate * 100 : undefined, 0)}%</b></span>
        <span>采纳版本 <b>{exp.accepted_count}</b></span>
        <span>被拒绝留档 <b>{exp.rejected_count}</b></span>
      </div>
      {exp.operator_holdout_champion && (
        <div className="holdout-line text-xs">
          <span>🔒 封存留出均分（仅操作员视图）<b className="text-green">{fmt(exp.operator_holdout_champion.score_mean)}</b></span>
        </div>
      )}
      <div className="budget-mini mt-sm">
        <div className="flex-between text-xs muted mb-xs">
          <span>环境步数预算</span>
          <span>{fmtCompact(exp.total_environment_steps)} / {fmtCompact(exp.max_environment_steps)}</span>
        </div>
        <div className="progress-track slim"><div className="progress-fill bg-amber" style={{ width: `${(exp.budget_ratio || 0) * 100}%` }} /></div>
      </div>
      <div className="exp-card-actions" onClick={(e) => e.stopPropagation()}>
        <button className="btn btn-primary btn-sm" onClick={() => navigate(`/exp/${exp.experiment_id}`)}>进入控制台</button>
        <button className="btn btn-ghost btn-sm" onClick={() => navigate(`/exp/${exp.experiment_id}?tab=replay`)}>失败回放</button>
        <button className="btn btn-ghost btn-sm" onClick={() => navigate(`/exp/${exp.experiment_id}?tab=monitor`)}>继续进化</button>
      </div>
    </div>
  );
}

export function OverviewPage() {
  const { dataRevision, jobsRevision, sseConnected } = useStore();
  const [data, setData] = useState<OverviewData | null>(null);
  const [error, setError] = useState<string | null>(null);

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

  const totals = data?.totals;
  const activeJobs = (data?.recent_jobs || []).filter((j) => ['queued', 'running', 'cancelling'].includes(j.status));

  return (
    <div>
      <div className="hero-banner panel">
        <div>
          <div className="eyebrow">Heuristic Learning · Code Evolution Sandbox</div>
          <h1>让 Coding Agent 持续进化可运行的策略系统</h1>
          <p className="muted mb-0">
            不训练神经网络权重；每轮运行策略、收集失败证据与回放、修改代码和测试，经过沙盒测试、固定种子与隐藏留出集门禁后晋升或回滚。
          </p>
        </div>
        <button className="btn btn-primary btn-lg" onClick={() => navigate('/new')}>
          <Plus size={18} /> 新建进化实验
        </button>
      </div>

      {error && <div className="error-box mb-md">{error}</div>}

      <div className="stat-grid">
        <div className="stat-card">
          <div className="stat-icon"><Beaker size={20} /></div>
          <div className="muted text-xs">实验总数</div>
          <div className="stat-value">{totals?.experiments ?? '—'}</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon blue"><Activity size={20} /></div>
          <div className="muted text-xs">运行 / 排队任务</div>
          <div className="stat-value">{totals ? `${totals.active_jobs} / ${totals.queued_jobs}` : '—'}</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon green"><GitBranch size={20} /></div>
          <div className="muted text-xs">累计采纳版本数</div>
          <div className="stat-value">{totals?.total_accepted_versions ?? '—'}</div>
        </div>
        <div className="stat-card">
          <div className="stat-icon amber"><TrendingUp size={20} /></div>
          <div className="muted text-xs">累计环境步数消耗</div>
          <div className="stat-value">{fmtCompact(totals?.total_env_steps)}</div>
        </div>
      </div>

      <div className="two-col-layout mt-md">
        <div>
          <div className="section-head">
            <h2>实验项目</h2>
            <span className="muted text-xs">点击卡片查看版本谱系、代码差异与回放</span>
          </div>
          <div className="exp-grid">
            {(data?.experiments || []).map((e) => <ExperimentCard key={e.experiment_id} exp={e} />)}
          </div>
          {data && data.experiments.length === 0 && (
            <div className="panel empty-cta">
              <Sparkles size={32} className="text-blue" />
              <h3>还没有实验</h3>
              <p className="muted">用内置 Breakout 模板一键创建一个可离线跑通的进化实验，无需 API Key。</p>
              <button className="btn btn-primary" onClick={() => navigate('/new')}>创建第一个实验</button>
            </div>
          )}
        </div>
      </div>

      <div className="mt-lg">
        <div className="section-head">
          <h2><Activity size={18} /> 当前活动任务</h2>
          <a className="link-inline" href="#/jobs">查看完整任务队列 →</a>
        </div>
        {activeJobs.length === 0 ? (
          <div className="panel muted text-sm">
            <CheckCircle2 size={15} style={{ verticalAlign: 'middle', marginRight: 6 }} className="text-green" />
            当前没有正在运行或排队的任务。进入任一实验的“运行监控”标签可以继续触发进化。
          </div>
        ) : (
          <div className="space-y-md">
            {activeJobs.map((j) => <JobProgressCard key={j.job_id} job={j} />)}
          </div>
        )}
      </div>

      <div className="mt-lg panel muted text-xs">
        <b className="text-slate">调度器：</b>最大并发 {data?.system.scheduler.max_concurrent ?? 2} 个实验同时执行；同一实验上的多个任务自动按提交顺序串行，避免 Git 工作树冲突。任务状态持久化在 <code>{data?.system.root}/platform_jobs/</code>，服务重启后可恢复。
      </div>
    </div>
  );
}

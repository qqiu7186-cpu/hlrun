import { useEffect, useState } from 'react';
import { apiGet } from '../api';
import { ExperimentSummary, SystemInfo } from '../types';
import { Route, navigate } from '../router';
import { useStore } from '../store';
import { Activity, Beaker, FlaskConical, LayoutDashboard, ListChecks, Plus, Server } from 'lucide-react';

export function Layout({ route, children }: { route: Route; children: React.ReactNode }) {
  const { sseConnected, dataRevision, jobsRevision } = useStore();
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [system, setSystem] = useState<SystemInfo | null>(null);

  useEffect(() => {
    let alive = true;
    apiGet<{ experiments: ExperimentSummary[] }>('/api/experiments')
      .then((d) => { if (alive) setExperiments(d.experiments); })
      .catch(() => undefined);
    apiGet<SystemInfo>('/api/system')
      .then((d) => { if (alive) setSystem(d); })
      .catch(() => undefined);
    return () => { alive = false; };
  }, [dataRevision, jobsRevision]);

  const title =
    route.name === 'overview'
      ? '实验总览'
      : route.name === 'new'
        ? '新建进化实验'
        : route.name === 'jobs'
          ? '任务队列与监控'
          : `实验控制台 · ${route.expId || ''}`;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand" onClick={() => navigate('/overview')}>
          <div className="brand-icon"><FlaskConical size={24} /></div>
          <div>
            <div className="brand-title">HLRun</div>
            <div className="brand-sub">启发式策略进化平台</div>
          </div>
        </div>

        <nav className="side-nav">
          <div className={`side-link ${route.name === 'overview' ? 'active' : ''}`} onClick={() => navigate('/overview')}>
            <LayoutDashboard size={16} /> 总览仪表盘
          </div>
          <div className={`side-link ${route.name === 'new' ? 'active' : ''}`} onClick={() => navigate('/new')}>
            <Plus size={16} /> 新建实验任务
          </div>
          <div className={`side-link ${route.name === 'jobs' ? 'active' : ''}`} onClick={() => navigate('/jobs')}>
            <ListChecks size={16} /> 任务队列调度
          </div>
        </nav>

        <div className="side-section">
          <div className="side-section-head">
            <span>最近实验</span>
            <Beaker size={13} />
          </div>
          {experiments.slice(0, 8).map((e) => (
            <div
              key={e.experiment_id}
              className={`side-exp-item ${route.expId === e.experiment_id ? 'active' : ''}`}
              onClick={() => navigate(`/exp/${e.experiment_id}`)}
              title={`${e.experiment_id} · champion ${e.champion_version}`}
            >
              <span className={`dot ${e.busy ? 'dot-amber pulse-dot' : 'dot-green'}`} />
              <span className="side-exp-name">{e.experiment_id}</span>
              <span className="tag tag-blue tag-tiny mono">{e.champion_version}</span>
            </div>
          ))}
          {experiments.length === 0 && <div className="muted text-xs" style={{ padding: '8px 12px' }}>暂无实验</div>}
        </div>

        <div className="sidebar-footer">
          <div className="flex-center gap-xs text-xs muted"><Server size={12} /> <span>v0.1.0 · Apache-2.0</span></div>
          <div className="text-xs muted mt-xs">Python {system?.python || '—'} · 零权重训练</div>
        </div>
      </aside>

      <div className="main-wrap">
        <header className="topbar">
          <div className="topbar-left">
            <Activity size={16} className="text-blue" />
            <span className="font-semibold">{title}</span>
          </div>
          <div className="topbar-right">
            <div className="scheduler-pill text-xs">
              <span>调度</span>
              <b>运行 {system?.scheduler.active ?? 0}/{system?.scheduler.max_concurrent ?? 2}</b>
              <span className="muted">排队 {system?.scheduler.queued ?? 0}</span>
            </div>
            <span className={`tag ${system?.docker_available ? 'tag-green' : 'tag-slate'}`}>Docker {system?.docker_available ? '可用' : '未连接'}</span>
            <span className={`live-pill ${sseConnected ? 'live-on' : 'live-off'}`} title="SSE 实时事件流连接状态">
              <span className={`dot ${sseConnected ? 'dot-green' : 'dot-amber'}`} />
              {sseConnected ? '实时推送已连接' : '重连/轮询中'}
            </span>
          </div>
        </header>
        <main className="page-content">{children}</main>
      </div>
    </div>
  );
}

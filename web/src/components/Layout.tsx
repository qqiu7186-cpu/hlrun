import { useEffect, useState } from 'react';
import { apiGet } from '../api';
import { ExperimentSummary, SystemInfo } from '../types';
import { Route, navigate } from '../router';
import { useStore } from '../store';
import {
  ChevronDown, ChevronRight, Download, FlaskConical, FolderKanban,
  Layers, ListChecks, Plus, Share2, Home, ArrowLeft,
} from 'lucide-react';

export function Layout({ route, children }: { route: Route; children: React.ReactNode }) {
  const { sseConnected, dataRevision, jobsRevision, notify } = useStore();
  const [experiments, setExperiments] = useState<ExperimentSummary[]>([]);
  const [system, setSystem] = useState<SystemInfo | null>(null);
  const [expOpen, setExpOpen] = useState(true);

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

  const handleShare = async () => {
    const url = window.location.href;
    try {
      await navigator.clipboard.writeText(url);
      notify('success', '链接已复制', url);
    } catch {
      notify('info', '当前页面链接', url);
    }
  };

  const handleExport = () => {
    const payload = {
      exported_at: new Date().toISOString(),
      route: window.location.hash,
      experiments: experiments.map((e) => ({
        experiment_id: e.experiment_id,
        environment: e.environment,
        champion_version: e.champion_version,
        score_mean: e.champion?.score_mean,
        success_rate: e.champion?.success_rate,
        accepted_count: e.accepted_count,
        rejected_count: e.rejected_count,
      })),
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `hlrun-export-${new Date().toISOString().slice(0, 10)}.json`;
    a.click();
    URL.revokeObjectURL(url);
    notify('success', '已导出实验摘要 JSON');
  };

  const showBack = route.name === 'experiment' || route.name === 'new' || route.name === 'jobs';

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand" onClick={() => navigate('/overview')}>
          <span className="brand-mark" aria-hidden="true">h</span>
          <span className="brand-word">hlrun</span>
          <span className="brand-tag">平台</span>
        </div>

        <nav className="side-nav" aria-label="主导航">
          <div className={`side-link ${route.name === 'overview' ? 'active' : ''}`} onClick={() => navigate('/overview')}>
            <FolderKanban size={16} /> <span>实验总览</span>
          </div>
          <div className={`side-link ${route.name === 'new' ? 'active' : ''}`} onClick={() => navigate('/new')}>
            <Plus size={16} /> <span>新建实验</span>
          </div>
          <div className={`side-link ${route.name === 'jobs' ? 'active' : ''}`} onClick={() => navigate('/jobs')}>
            <ListChecks size={16} /> <span>任务队列</span>
            {(system?.scheduler.active || system?.scheduler.queued) ? (
              <span className="nav-count">{system?.scheduler.active || 0} 运行</span>
            ) : null}
          </div>
        </nav>

        <div className="side-group">
          <button className="side-group-head" onClick={() => setExpOpen((o) => !o)} aria-expanded={expOpen}>
            <span className="side-group-title"><Layers size={15} /> 实验项目 <span className="side-group-count">{experiments.length}</span></span>
            {expOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
          </button>
          {expOpen && (
            <div className="side-sublist">
              {experiments.map((e) => (
                <div
                  key={e.experiment_id}
                  className={`side-subitem ${route.expId === e.experiment_id ? 'active' : ''}`}
                  onClick={() => navigate(`/exp/${e.experiment_id}`)}
                  title={`${e.experiment_id}（当前 ${e.champion_version}）`}
                >
                  <span className={`nav-dot ${e.busy ? 'busy' : ''}`} />
                  <span className="side-subitem-name">{e.experiment_id}</span>
                  <span className="side-subitem-ver mono">{e.champion_version}</span>
                </div>
              ))}
              {experiments.length === 0 && <div className="side-empty">还没有实验</div>}
            </div>
          )}
        </div>

        <div className="sidebar-footer">
          <div className="muted text-xs">hlrun v0.1.0 · Apache-2.0</div>
          <div className="muted text-xs mt-xs">启发式学习策略进化平台</div>
        </div>
      </aside>

      <div className="main-wrap">
        <header className="topbar">
          <div className="topbar-left">
            {showBack && (
              <button className="icon-btn-plain" title="返回实验总览" aria-label="返回实验总览" onClick={() => navigate('/overview')}>
                <ArrowLeft size={16} />
              </button>
            )}
            <nav className="breadcrumb" aria-label="面包屑">
              <span className="crumb" onClick={() => navigate('/overview')}><Home size={13} /> 首页</span>
              {route.name === 'overview' && <><ChevronRight size={13} className="crumb-sep" /><span className="crumb-current">实验总览</span></>}
              {route.name === 'new' && <><ChevronRight size={13} className="crumb-sep" /><span className="crumb-current">新建实验</span></>}
              {route.name === 'jobs' && <><ChevronRight size={13} className="crumb-sep" /><span className="crumb-current">任务队列</span></>}
              {route.name === 'experiment' && (
                <>
                  <ChevronRight size={13} className="crumb-sep" />
                  <span className="crumb" onClick={() => navigate('/overview')}>实验</span>
                  <ChevronRight size={13} className="crumb-sep" />
                  <span className="crumb-current mono">{route.expId}</span>
                </>
              )}
            </nav>
          </div>

          <div className="topbar-right">
            <span className="sys-summary text-xs muted">
              调度 {system?.scheduler.active ?? 0}/{system?.scheduler.max_concurrent ?? 2} 运行 · 排队 {system?.scheduler.queued ?? 0}
            </span>
            <span className={`conn-text ${sseConnected ? 'conn-on' : 'conn-wait'}`}>
              <span className={`nav-dot ${sseConnected ? '' : 'busy'}`} /> {sseConnected ? '实时已连接' : '轮询中'}
            </span>
            <div className="topbar-actions">
              <button className="btn btn-ghost btn-sm" onClick={handleExport}><Download size={14} /> 导出</button>
              <button className="btn btn-ghost btn-sm" onClick={handleShare}><Share2 size={14} /> 分享</button>
            </div>
          </div>
        </header>
        <main className="page-content">{children}</main>
      </div>
    </div>
  );
}

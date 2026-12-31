import { useEffect, useMemo, useState } from 'react';
import { apiGet, apiPost } from '../api';
import { CompareDetail, ExperimentDetail, Job, RunRow } from '../types';
import { changeLabel, fmt, fmtCompact, fmtKpi, fmtPct, fmtSigned, kpiLabel, reasonLabel, statusBadge } from '../format';
import { navigate } from '../router';
import { useStore } from '../store';
import { ScoreCurve, FailureBars } from '../components/Charts';
import { DiffView } from '../components/DiffView';
import { ReplayPanel } from '../components/ReplayPanel';
import { VersionDrawer } from '../components/VersionDrawer';
import { JobProgressCard } from '../components/JobPanel';
import { Ban, FlaskConical, GitCompare, Play, RefreshCw, RotateCcw, Sparkles } from 'lucide-react';

type TabName = 'overview' | 'compare' | 'monitor' | 'replay' | 'data';

function runRefValue(r: RunRow): string {
  return r.accepted || r.git_commit !== 'uncommitted' ? r.policy_version : r.run_id;
}

const FAILURE_NOTES: Record<string, string> = {
  missed_ball: '球越过挡板底线。通常说明横向移动速度不足、墙面反弹后反应滞后或追球目标点偏差；建议查看漏球回放的末段轨迹，引入速度预测或落点预站位。',
  timeout: '回合达到最大步数仍未清台。策略可能保住了球，但击球角度过于垂直，导致球在已打穿的通道中重复往返；可考虑卡死检测与击球角度偏置。',
  policy_error: '策略代码抛出运行时异常。查看单测与回合 stderr，检查边界值与空列表防御。',
  unit_test_failed: '仓库回归测试或平台契约测试未通过。此时平台不会采信任何分数。',
  fallen: '机器人躯干触地过低或倾覆摔倒。高频高刚度振荡容易导致步态失相扑倒；检查摆幅与 PD 增益是否超出支撑能力，回放可拖拽旋转 3D 视角观察。',
  insufficient_progress: '机器人保持站立/存活但未达到目标前进距离。说明步态协调性或足部有效推进力不足；查看 3D 回放中的足端落点与地面行走尾迹线。',
};

export function ExperimentDetailPage({ expId, params }: { expId: string; params: URLSearchParams }) {
  const { dataRevision, jobsRevision, sseConnected, notify } = useStore();
  const [detail, setDetail] = useState<ExperimentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedRun, setSelectedRun] = useState<RunRow | null>(null);
  const [statusFilter, setStatusFilter] = useState<'all' | 'accepted' | 'rejected'>('all');
  const [selectedJobId, setSelectedJobId] = useState<string | undefined>(params.get('job') || undefined);

  const tabParam = (params.get('tab') as TabName) || 'overview';
  const tab: TabName = ['overview', 'compare', 'monitor', 'replay', 'data'].includes(tabParam) ? tabParam : 'overview';

  // Compare state
  const [cmpFrom, setCmpFrom] = useState('v1');
  const [cmpTo, setCmpTo] = useState('latest');
  const [cmpData, setCmpData] = useState<CompareDetail | null>(null);

  // Improve form state
  const [impMaxIter, setImpMaxIter] = useState(3);
  const [impBranches, setImpBranches] = useState(1);
  const [impAgent, setImpAgent] = useState<'demo' | 'command' | 'api' | 'session'>('api');
  const [impApiModel, setImpApiModel] = useState('deepseek-chat');
  const [impApiBaseUrl, setImpApiBaseUrl] = useState('https://api.deepseek.com/v1');
  const [impApiKeyEnv, setImpApiKeyEnv] = useState('DEEPSEEK_API_KEY');
  const [impApiKey, setImpApiKey] = useState('');
  const [impCommand, setImpCommand] = useState('claude -p --output-format json --permission-mode acceptEdits');
  const [impStrategy, setImpStrategy] = useState('best');
  const [impSmoke, setImpSmoke] = useState(0);
  const [impSandbox, setImpSandbox] = useState('');
  const [submittingImp, setSubmittingImp] = useState(false);

  // Eval form
  const [evalRef, setEvalRef] = useState('latest');
  const [evalSplit, setEvalSplit] = useState('dev');

  const loadDetail = async () => {
    try {
      const d = await apiGet<ExperimentDetail>(`/api/experiments/${encodeURIComponent(expId)}`);
      setDetail(d);
      setError(null);
    } catch (e: any) {
      setError(e.message || String(e));
    }
  };

  useEffect(() => {
    setDetail(null);
    setSelectedRun(null);
    setCmpFrom('v1');
    setCmpTo('latest');
    loadDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expId]);

  useEffect(() => {
    loadDetail();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataRevision, jobsRevision]);

  useEffect(() => {
    if (!sseConnected) {
      const t = window.setInterval(loadDetail, 5000);
      return () => clearInterval(t);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sseConnected]);

  useEffect(() => {
    if (!cmpTo || cmpTo === 'latest') {
      if (detail?.champion_version) setCmpTo(detail.champion_version);
    }
  }, [detail?.champion_version, cmpTo]);

  const effectiveCmpTo = useMemo(() => {
    if (!detail) return 'v1';
    if (cmpTo && cmpTo !== 'latest' && detail.runs.some((r) => runRefValue(r) === cmpTo)) return cmpTo;
    return detail.champion_version || 'v1';
  }, [cmpTo, detail]);

  const effectiveCmpFrom = useMemo(() => {
    if (!detail) return 'v1';
    if (cmpFrom && detail.runs.some((r) => runRefValue(r) === cmpFrom)) return cmpFrom;
    return 'v1';
  }, [cmpFrom, detail]);

  useEffect(() => {
    if (tab === 'compare' && detail) {
      const from = effectiveCmpFrom;
      const to = effectiveCmpTo;
      apiGet<CompareDetail>(`/api/experiments/${encodeURIComponent(expId)}/compare?from=${encodeURIComponent(from)}&to=${encodeURIComponent(to)}`)
        .then(setCmpData)
        .catch((e) => { setCmpData(null); setError(e.message); });
    }
  }, [tab, effectiveCmpFrom, effectiveCmpTo, detail?.summary?.run_count, expId]);

  useEffect(() => {
    const j = params.get('job');
    if (j) setSelectedJobId(j);
  }, [params]);

  const switchTab = (t: TabName, extra = '') => {
    navigate(`/exp/${expId}?tab=${t}${extra}`);
  };

  const versionOptions = useMemo(() => {
    if (!detail) return [] as Array<{ value: string; label: string }>;
    return detail.runs.map((r) => ({
      value: runRefValue(r),
      label: `${r.policy_version}${r.accepted ? '' : ` (${r.run_id} 未采纳)`} · mean ${r.score_mean ?? '—'}`,
    }));
  }, [detail]);

  const filteredRuns = useMemo(() => {
    if (!detail) return [];
    const reversed = [...detail.runs].reverse();
    return reversed.filter((r) => {
      if (statusFilter === 'accepted') return r.accepted;
      if (statusFilter === 'rejected') return !r.accepted && r.change_type !== 'operator_eval';
      return true;
    });
  }, [detail, statusFilter]);

  const selectedJob = useMemo(() => {
    if (!detail) return undefined;
    if (selectedJobId) return detail.jobs.find((j) => j.job_id === selectedJobId) || detail.jobs[0];
    return detail.jobs.find((j) => ['queued', 'running', 'cancelling'].includes(j.status)) || detail.jobs[0];
  }, [detail, selectedJobId]);

  if (error && !detail) return <div className="panel error-box">{error}</div>;
  if (!detail) return <div className="panel muted">正在加载实验数据…</div>;

  const s = detail.summary;
  const champ = s.champion;
  const champFullRun = detail.runs.find((r) => r.policy_version === s.champion_version) || detail.runs[detail.runs.length - 1];
  const champKpis = champFullRun?.kpis || {};
  const base = s.baseline;
  const delta = (champ?.score_mean ?? 0) - (base?.score_mean ?? 0);
  const evaluatedRuns = detail.runs.filter((r) => r.tests_passed !== null);
  const passRate = evaluatedRuns.length ? evaluatedRuns.filter((r) => r.tests_passed).length / evaluatedRuns.length : null;
  const topFailure = Object.entries(champ?.failure_reasons || {})[0];

  const submitImprove = async () => {
    setSubmittingImp(true);
    try {
      const job = await apiPost<Job>(`/api/experiments/${encodeURIComponent(expId)}/improve`, {
        max_iterations: impMaxIter,
        branches: impBranches,
        agent: impAgent,
        command: impCommand,
        api_model: impApiModel, api_base_url: impApiBaseUrl, api_key_env: impApiKeyEnv,
        api_key: impApiKey || undefined,
        parent_strategy: impStrategy,
        smoke_seeds: impSmoke,
        sandbox: impSandbox || undefined,
      });
      setSelectedJobId(job.job_id);
      notify('info', '进化任务已提交', job.job_id);
      await loadDetail();
    } catch (e: any) {
      notify('error', '提交进化失败', e.message);
    } finally {
      setSubmittingImp(false);
    }
  };

  const submitEval = async () => {
    try {
      const job = await apiPost<Job>(`/api/experiments/${encodeURIComponent(expId)}/evaluate`, { ref: evalRef, split: evalSplit });
      setSelectedJobId(job.job_id);
      notify('info', '评估任务已排队', `${evalRef} · ${evalSplit}`);
      await loadDetail();
    } catch (e: any) {
      notify('error', '评估提交失败', e.message);
    }
  };

  return (
    <div>
      <div className="exp-header-unframed">
        <div className="flex-between wrap gap-md">
          <div>
            <h1 className="page-title mono mb-xs">{s.experiment_id}</h1>
            <div className="page-subtitle">
              环境 <span className="mono">{s.environment === 'ant' ? 'MuJoCo Ant (3D)' : s.environment === 'dispatch' ? '工业排产 (dispatch)' : s.environment}</span>（{s.sandbox_backend} 沙盒）
              <span className="meta-sep">|</span> dev 种子 {s.dev_seeds.length} 个
              <span className="meta-sep">|</span> 隐藏留出 {s.holdout_count} 个
              {s.busy && <span className="text-amber font-semibold" style={{ marginLeft: 8 }}>（有后台任务正在运行）</span>}
            </div>
          </div>
          <div className="flex-center wrap gap-xs">
            <button className="btn btn-ghost btn-sm" onClick={loadDetail}><RefreshCw size={14} /> 刷新</button>
            <button className="btn btn-primary btn-sm" onClick={() => switchTab('monitor')}>继续进化</button>
          </div>
        </div>
        <div className="champion-inline mt-sm">
          当前 Champion：<span className="mono font-semibold text-blue">{s.champion_version}</span>
        </div>
      </div>

      <div className="tab-bar">
        {(
          [
            ['overview', '概览与版本'],
            ['compare', '版本对比 Diff'],
            ['monitor', '运行与任务监控'],
            ['replay', '失败回放查看器'],
            ['data', '账本与环境契约'],
          ] as Array<[TabName, string]>
        ).map(([k, label]) => (
          <button key={k} className={`tab-btn ${tab === k ? 'active' : ''}`} onClick={() => switchTab(k)}>{label}</button>
        ))}
      </div>

      {tab === 'overview' && (
        <div>
          <div className="kpi-grid mt-md">
            <div className="stat-card"><div className="muted text-xs">{s.environment === 'ant' ? 'Champion Dev 前进距离得分' : 'Champion Dev 均分'}</div><div className="stat-value">{fmt(champ?.score_mean)}</div><div className={`text-xs ${delta >= 0 ? 'text-green' : 'text-red'}`}>相对基线 {fmtSigned(delta)}</div></div>
            <div className="stat-card"><div className="muted text-xs">Dev 成功率 / 超时率</div><div className="stat-value text-sm-value">{fmtPct(champ?.success_rate)} / {fmtPct(champ?.timeout_rate)}</div><div className="muted text-xs">均方差 {fmt(champ?.score_std)}</div></div>
            <div className="stat-card"><div className="muted text-xs">🔒 隐藏留出均分（仅管理员）</div><div className="stat-value text-green">{fmt(s.operator_holdout_champion?.score_mean)}</div><div className="muted text-xs">基线留出 {fmt(detail.operator_holdout[base?.run_id || '']?.score_mean)} · 不回传给 Agent</div></div>
            <div className="stat-card"><div className="muted text-xs">单测 / 契约测试通过率</div><div className="stat-value">{passRate !== null ? fmtPct(passRate) : '—'}</div><div className="muted text-xs">统计 {evaluatedRuns.length} 次候选测试</div></div>
          </div>

          {Object.keys(champKpis).length > 0 && (
            <div className="panel mt-md">
              <div className="flex-between wrap gap-xs mb-sm">
                <h2 className="panel-title mb-0">Champion 业务运营指标（dev 固定种子）</h2>
                <span className="text-xs muted">约束门禁在 dev 与隐藏旺季留出集同时生效</span>
              </div>
              <div className="flex-center wrap gap-md">
                {Object.entries(champKpis).map(([k, v]) => (
                  <div key={k} className="text-sm">
                    <span className="muted">{kpiLabel(k, s.task_spec?.kpi_labels)}：</span>
                    <b className="mono text-ink">{fmtKpi(k, Number(v))}</b>
                  </div>
                ))}
              </div>
            </div>
          )}
          <div className="two-one-grid mt-md">
            <div className="panel">
              <div className="flex-between mb-sm">
                <h2 className="panel-title mb-0">得分演化曲线（dev 固定种子）</h2>
                <span className="muted text-xs">点击节点查看提案与 diff</span>
              </div>
              <ScoreCurve
                runs={detail.runs.filter((r) => r.change_type !== 'operator_eval' && r.score_mean !== null)}
                selectedRunId={selectedRun?.run_id}
                onSelectRun={(r) => setSelectedRun(r)}
              />
            </div>
            <div className="panel">
              <h2 className="panel-title">{s.environment === 'dispatch' || detail.runs.some(r => r.kpis && Object.keys(r.kpis).length) ? '业务 KPI 与当前瓶颈' : '当前主要问题（Champion）'}</h2>
              <FailureBars reasons={champ?.failure_reasons || {}} />
              {topFailure && (
                <div className="info-box text-xs mt-md">
                  <b>{reasonLabel(topFailure[0])}（{topFailure[1]} 局失败）</b>：{FAILURE_NOTES[topFailure[0]] || '请结合失败回放定位具体触发条件。'}
                </div>
              )}
              <div className="flex-wrap gap-xs mt-sm">
                <button className="btn btn-primary btn-sm" onClick={() => switchTab('replay')}>查看失败回放</button>
                <button className="btn btn-ghost btn-sm" onClick={() => switchTab('compare')}>与基线做 Diff 对比</button>
              </div>
            </div>
          </div>

          <div className="panel mt-md">
            <div className="flex-between wrap gap-sm mb-md">
              <div className="flex-center gap-sm">
                <h2 className="panel-title mb-0">版本与候选实验记录</h2>
                <div className="seg-group">
                  <button className={`seg-btn ${statusFilter === 'all' ? 'active' : ''}`} onClick={() => setStatusFilter('all')}>全部</button>
                  <button className={`seg-btn ${statusFilter === 'accepted' ? 'active' : ''}`} onClick={() => setStatusFilter('accepted')}>已采纳</button>
                  <button className={`seg-btn ${statusFilter === 'rejected' ? 'active' : ''}`} onClick={() => setStatusFilter('rejected')}>被拒绝/回滚</button>
                </div>
              </div>
              <div className="flex-center wrap gap-xs">
                <span className="muted text-xs">快速对比：</span>
                <select className="select-sm" value={effectiveCmpFrom} onChange={(e) => setCmpFrom(e.target.value)}>
                  {versionOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <span className="muted">→</span>
                <select className="select-sm" value={effectiveCmpTo} onChange={(e) => setCmpTo(e.target.value)}>
                  {versionOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <button className="btn btn-primary btn-sm" onClick={() => switchTab('compare')}><GitCompare size={13} /> 对比</button>
              </div>
            </div>
            <div className="table-wrap">
              <table className="data-table hover-rows">
                <thead>
                  <tr><th>版本 / run</th><th>类型</th><th>门禁状态</th><th>Dev 均分 ± 方差</th><th>最差</th><th>成功率</th><th>复杂度</th><th>失败分类</th><th>假设 / 结果</th><th>操作</th></tr>
                </thead>
                <tbody>
                  {filteredRuns.map((r) => (
                    <tr key={r.run_id} onClick={() => setSelectedRun(r)} style={{ cursor: 'pointer' }}>
                      <td><b className="mono">{r.policy_version}</b><div className="muted text-xs mono">{r.run_id}</div></td>
                      <td><span className="tag tag-slate">{changeLabel(r.change_type)}</span></td>
                      <td>
                        {r.accepted
                          ? (r.policy_version === s.champion_version ? <span className="badge badge-green">Champion</span> : <span className="badge badge-blue">已采纳</span>)
                          : <span className="badge badge-red" title={r.rejection_reason || ''}>未采纳</span>}
                      </td>
                      <td className="mono font-semibold">{fmt(r.score_mean)} <span className="muted text-xs">± {fmt(r.score_std)}</span></td>
                      <td className="mono">{fmt(r.score_worst, 0)}</td>
                      <td className="mono">{fmtPct(r.success_rate)}</td>
                      <td className="mono">{fmt(r.complexity_score, 1)}</td>
                      <td className="text-xs">
                        {Object.entries(r.failure_reasons || {}).slice(0, 2).map(([k, v]) => <span key={k} className="mr-xs">{reasonLabel(k)}×{v}</span>)}
                      </td>
                      <td className="max-w-280 text-xs"><div className="truncate-2">{r.hypothesis || r.rejection_reason || '—'}</div></td>
                      <td onClick={(e) => e.stopPropagation()}>
                        <div className="flex-center gap-xs">
                          <button className="btn btn-ghost btn-xs" onClick={() => setSelectedRun(r)}>详情</button>
                          {r.episodes && r.episodes.length > 0 && (
                            <button className="btn btn-ghost btn-xs" onClick={() => switchTab('replay', `&ref=${encodeURIComponent(r.policy_version)}`)}>回放</button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === 'compare' && (
        <div className="mt-md">
          <div className="panel">
            <div className="flex-between wrap gap-md">
              <div className="flex-center wrap gap-sm">
                <h2 className="panel-title mb-0">版本 A</h2>
                <select value={effectiveCmpFrom} onChange={(e) => setCmpFrom(e.target.value)}>
                  {versionOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <span className="muted">对比</span>
                <h2 className="panel-title mb-0">版本 B</h2>
                <select value={effectiveCmpTo} onChange={(e) => setCmpTo(e.target.value)}>
                  {versionOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
              </div>
              <div className="muted text-xs">左侧 v1 基线 vs 右侧当前 champion，可同时看分数、复杂度、逐种子与源码差异</div>
            </div>
            {cmpData && (
              <>
                <div className="kpi-grid mt-md">
                  {(
                    [
                      ['score_mean', 'Dev 均分差值 (B−A)'],
                      ['success_rate', '通关率差值'],
                      ['timeout_rate', '超时率差值'],
                      ['score_std', '方差差值'],
                    ] as Array<[string, string]>
                  ).map(([k, label]) => {
                    const val = cmpData.delta_b_minus_a?.[k] ?? 0;
                    const good = k === 'timeout_rate' ? val <= 0 : val >= 0;
                    const display = k.includes('rate') ? `${val >= 0 ? '+' : ''}${(val * 100).toFixed(1)}%` : fmtSigned(val);
                    return (
                      <div key={k} className="mini-metric card-mini"><span className="muted text-xs">{label}</span><b className={`big-metric ${good ? 'text-green' : 'text-red'}`}>{display}</b></div>
                    );
                  })}
                </div>
                <div className="muted text-xs mt-sm">复杂度变化：<b className={cmpData.complexity_delta <= 0 ? 'text-green' : 'text-amber'}>{fmtSigned(cmpData.complexity_delta, 2)}</b></div>
              </>
            )}
          </div>

          {cmpData && cmpData.per_seed?.length > 0 && (
            <div className="panel mt-md">
              <h2 className="panel-title">逐种子得分与终止原因对比</h2>
              <div className="table-wrap">
                <table className="data-table">
                  <thead><tr><th>Seed</th><th>版本 A 得分</th><th>A 终止原因</th><th>版本 B 得分</th><th>B 终止原因</th><th>差值 (B−A)</th><th>胜负</th></tr></thead>
                  <tbody>
                    {cmpData.per_seed.map((r) => (
                      <tr key={r.seed}>
                        <td className="mono">{r.seed}</td>
                        <td className="mono">{r.score_a}</td>
                        <td className="text-xs">{reasonLabel(r.reason_a)}</td>
                        <td className="mono">{r.score_b}</td>
                        <td className="text-xs">{reasonLabel(r.reason_b)}</td>
                        <td className={`mono font-semibold ${(r.delta || 0) >= 0 ? 'text-green' : 'text-red'}`}>{fmtSigned(r.delta)}</td>
                        <td>{(r.delta || 0) > 0 ? <span className="tag tag-green">B 胜</span> : (r.delta || 0) < 0 ? <span className="tag tag-red">A 胜</span> : <span className="tag tag-slate">平</span>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {cmpData && (
            <div className="panel mt-md">
              <div className="flex-between mb-xs">
                <h2 className="panel-title mb-0">代码差异（git diff）</h2>
                <span className="muted text-xs mono">{cmpData.diff_stat}</span>
              </div>
              <DiffView diff={cmpData.diff} maxHeight={620} />
            </div>
          )}
        </div>
      )}

      {tab === 'monitor' && (
        <div className="mt-md monitor-grid">
          <div className="monitor-left">
            <div className="panel mb-md">
              <h2 className="panel-title">提交新进化任务</h2>
              <p className="muted text-xs mt-xs">任务进入后台队列异步执行；同一实验的其他任务会排队等待，不会并发污染 Git 仓库。可随时取消。</p>
              <div className="seg-group mb-sm">
                <button className={`seg-btn ${impAgent === 'api' ? 'active' : ''}`} onClick={() => setImpAgent('api')}>模型 API 直连</button>
                <button className={`seg-btn ${impAgent === 'command' ? 'active' : ''}`} onClick={() => setImpAgent('command')}>外部 Coding Agent CLI</button>
                <button className={`seg-btn ${impAgent === 'session' ? 'active' : ''}`} onClick={() => setImpAgent('session')}>外部会话桥</button>
                <button className={`seg-btn ${impAgent === 'demo' ? 'active' : ''}`} onClick={() => setImpAgent('demo')}>自检夹具 (Demo)</button>
              </div>
              {impAgent === 'api' && (
                <div className="form-row mb-sm">
                  <label>模型名称 / Base URL / 密钥环境变量（或临时密钥）</label>
                  <div className="three-col-form mb-xs">
                    <input value={impApiModel} onChange={(e) => setImpApiModel(e.target.value)} placeholder="deepseek-chat" />
                    <input value={impApiBaseUrl} onChange={(e) => setImpApiBaseUrl(e.target.value)} placeholder="https://api.deepseek.com/v1" />
                    <input value={impApiKeyEnv} onChange={(e) => setImpApiKeyEnv(e.target.value)} placeholder="DEEPSEEK_API_KEY" />
                  </div>
                  <input type="password" value={impApiKey} onChange={(e) => setImpApiKey(e.target.value)} placeholder="可选：临时 API 密钥（不填则用环境变量）" autoComplete="off" />
                </div>
              )}
              {impAgent === 'session' && <div className="info-box text-xs mb-sm">会话桥模式下平台会在服务端状态目录的 <code>hl_sessions/job-*</code> 下写好本轮 TASK.md 与证据文件，并把结果展示在下方实时日志。外部 Coding Agent 按说明提交 proposal 后平台自动接续评估。</div>}
              {impAgent === 'command' && (
                <div className="form-row mb-sm">
                  <label>Agent 命令（stdin 接收 prompt）</label>
                  <input className="mono text-xs" value={impCommand} onChange={(e) => setImpCommand(e.target.value)} />
                </div>
              )}
              <div className="three-col-form">
                <div className="form-row"><label>最大迭代轮数</label><input type="number" min={1} max={50} value={impMaxIter} onChange={(e) => setImpMaxIter(parseInt(e.target.value, 10))} /></div>
                <div className="form-row"><label>并行分支数</label><input type="number" min={1} max={8} value={impBranches} onChange={(e) => setImpBranches(parseInt(e.target.value, 10))} /></div>
                <div className="form-row"><label>Smoke 种子数</label><input type="number" min={0} value={impSmoke} onChange={(e) => setImpSmoke(parseInt(e.target.value, 10))} /></div>
              </div>
              <div className="two-col-form mt-sm">
                <div className="form-row">
                  <label>父代策略</label>
                  <select value={impStrategy} onChange={(e) => setImpStrategy(e.target.value)}>
                    <option value="best">best</option><option value="score_child_prop">score_child_prop</option><option value="random">random</option>
                  </select>
                </div>
                <div className="form-row">
                  <label>沙盒覆盖（可选）</label>
                  <select value={impSandbox} onChange={(e) => setImpSandbox(e.target.value)}>
                    <option value="">沿用实验默认</option><option value="local">local</option><option value="docker">docker</option>
                  </select>
                </div>
              </div>
              <button className="btn btn-primary mt-md" disabled={submittingImp} onClick={submitImprove}>
                <Sparkles size={15} /> {submittingImp ? '提交中…' : '提交进化任务到队列'}
              </button>
            </div>

            <div className="panel mb-md">
              <h2 className="panel-title">手动评估某个版本</h2>
              <div className="flex-center wrap gap-xs">
                <select value={evalRef} onChange={(e) => setEvalRef(e.target.value)}>
                  <option value="latest">latest (champion)</option>
                  {versionOptions.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </select>
                <select value={evalSplit} onChange={(e) => setEvalSplit(e.target.value)}>
                  <option value="dev">dev 开发集</option><option value="smoke">smoke 快测</option><option value="holdout">holdout 留出（管理员）</option><option value="audit">audit 审计（管理员）</option>
                </select>
                <button className="btn btn-ghost" onClick={submitEval}><FlaskConical size={14} /> 后台评估</button>
              </div>
            </div>

            <div className="panel">
              <h2 className="panel-title">本实验的任务历史 ({detail.jobs.length})</h2>
              {detail.jobs.length === 0 ? (
                <div className="muted text-sm">尚未从平台启动过任务（当前实验可能由 CLI 创建）。上方提交一个任务即可开始实时监控。</div>
              ) : (
                <div className="space-y-xs">
                  {detail.jobs.map((j) => {
                    const b = statusBadge(j.status);
                    const sel = selectedJob?.job_id === j.job_id;
                    return (
                      <div key={j.job_id} className={`job-pick-row ${sel ? 'selected' : ''}`} onClick={() => setSelectedJobId(j.job_id)}>
                        <div className="flex-between text-xs">
                          <span><span className={`badge ${b.cls} mr-xs`}>{b.label}</span> {j.label}</span>
                          <span className="mono muted">{(j.progress?.percent || 0).toFixed(0)}%</span>
                        </div>
                        <div className="text-xs muted mono mt-xs">{j.job_id} · {j.created_at?.replace('T', ' ')}</div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          </div>

          <div className="monitor-right">
            {selectedJob ? (
              <>
                <div className="panel mb-md">
                  <JobProgressCard job={selectedJob} onChanged={loadDetail} />
                </div>
                <div className="panel">
                  <div className="flex-between mb-sm">
                    <h2 className="panel-title mb-0">实时运行日志流</h2>
                    <span className={`tag ${sseConnected ? 'tag-green' : 'tag-amber'}`}>{sseConnected ? 'SSE 实时推送中' : '轮询模式'}</span>
                  </div>
                  <div className="log-terminal log-terminal-tall">
                    {selectedJob.log_lines?.length ? selectedJob.log_lines.join('\n') : '等待事件日志…'}
                  </div>
                </div>
              </>
            ) : (
              <div className="panel muted">选择左侧任务查看进度、门禁决策与实时日志。</div>
            )}
          </div>
        </div>
      )}

      {tab === 'replay' && (
        <div className="mt-md">
          <ReplayPanel expId={expId} runs={detail.runs} initialRef={params.get('ref') || undefined} />
        </div>
      )}

      {tab === 'data' && (
        <div className="two-col-equal mt-md">
          <div className="panel">
            <h2 className="panel-title">环境契约与门禁阈值（只读）</h2>
            <pre className="code-viewer">{JSON.stringify({
              platform_fingerprint: detail.manifest.platform_fingerprint,
              max_steps: detail.manifest.max_steps,
              seeds: detail.manifest.seeds,
              holdout_count: (detail.manifest.holdout_seeds || []).length,
              audit_count: (detail.manifest.audit_seeds || []).length,
              thresholds: detail.manifest.thresholds,
              budgets: detail.manifest.budgets,
              sandbox: detail.manifest.sandbox,
            }, null, 2)}</pre>
          </div>
          <div className="panel">
            <h2 className="panel-title">Git 版本历史与账本统计</h2>
            <pre className="code-viewer" style={{ minHeight: 120 }}>{detail.git_log || '(no commits)'}</pre>
            <div className="kv-stack text-sm mt-sm">
              <div><span className="muted">累计环境步数（含留出/测试/评估）：</span><b>{detail.summary.total_environment_steps.toLocaleString()}</b></div>
              <div><span className="muted">账本环境步数预算：</span>{detail.summary.max_environment_steps?.toLocaleString()}</div>
              <div><span className="muted">累计 LLM API 成本（若 Agent 上报）：</span><b>${fmt(detail.summary.total_api_cost_usd, 4)}</b></div>
              <div><span className="muted">不可变账本文件：</span><code>trials.jsonl</code>（拒绝与失败永久留档，绝不删改）</div>
            </div>
          </div>
        </div>
      )}

      {selectedRun && detail && (
        <VersionDrawer
          expId={expId}
          run={selectedRun}
          detail={detail}
          kpiLabels={s.task_spec?.kpi_labels}
          onClose={() => setSelectedRun(null)}
          onRollback={() => { loadDetail(); notify('success', '已回滚 champion 指针'); }}
        />
      )}
    </div>
  );
}

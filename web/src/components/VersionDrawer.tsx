import { useEffect, useState } from 'react';
import { apiGet, apiPost } from '../api';
import { ExperimentDetail, RunRow, VersionDetail } from '../types';
import { changeLabel, fmt, fmtKpi, fmtPct, kpiLabel, reasonLabel } from '../format';
import { navigate } from '../router';
import { DiffView } from './DiffView';
import { FailureBars } from './Charts';
import { GitCommitHorizontal, RotateCcw, X } from 'lucide-react';

export function VersionDrawer({
  expId,
  run,
  onClose,
  onRollback,
  kpiLabels,
}: {
  expId: string;
  run: RunRow;
  detail: ExperimentDetail;
  onClose: () => void;
  onRollback: () => void;
  kpiLabels?: Record<string, string>;
}) {
  const [vd, setVd] = useState<VersionDetail | null>(null);
  const [tab, setTab] = useState<'diff' | 'files' | 'episodes'>('diff');
  const [activeFile, setActiveFile] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [rollingBack, setRollingBack] = useState(false);

  useEffect(() => {
    let alive = true;
    setVd(null);
    apiGet<VersionDetail>(`/api/experiments/${encodeURIComponent(expId)}/versions/${encodeURIComponent(run.run_id)}`)
      .then((d) => {
        if (!alive) return;
        setVd(d);
        const keys = Object.keys(d.files || {});
        setActiveFile(keys.includes('controller.py') ? 'controller.py' : keys[0] || '');
      })
      .catch((e) => { if (alive) setErr(e.message); });
    return () => { alive = false; };
  }, [expId, run.run_id]);

  const canRollback = run.accepted && run.git_commit !== 'uncommitted';

  const doRollback = async () => {
    if (!window.confirm(`确认将 champion 回滚到 ${run.policy_version}（${run.run_id}）？\n历史版本与 tag 不会被删除，只是移动 champion 指针。`)) return;
    setRollingBack(true);
    try {
      await apiPost(`/api/experiments/${encodeURIComponent(expId)}/rollback`, { ref: run.run_id, confirm: true });
      onRollback();
      onClose();
    } catch (e: any) {
      window.alert(`回滚失败：${e.message || e}`);
    } finally {
      setRollingBack(false);
    }
  };

  const fb = run.proposal?.feedback;

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-header">
          <div>
            <div className="flex-center gap-sm">
              <h2 className="mono mb-0">{run.policy_version}</h2>
              <span className={`tag ${run.accepted ? 'tag-green' : 'tag-red'}`}>{run.accepted ? '已采纳版本' : '未采纳 / 被拒绝'}</span>
              <span className="tag tag-slate">{changeLabel(run.change_type)}</span>
            </div>
            <div className="muted text-xs mono mt-xs flex-center gap-sm">
              <GitCommitHorizontal size={14} /> commit: {run.git_commit} · run_id: {run.run_id} · diff_id: {run.diff_identifier}
            </div>
          </div>
          <div className="flex-center gap-xs">
            {canRollback && (
              <button className="btn btn-ghost btn-sm" disabled={rollingBack} onClick={doRollback}>
                <RotateCcw size={14} /> {rollingBack ? '回滚中…' : 'champion 回滚到此版'}
              </button>
            )}
            <button className="icon-btn" onClick={onClose} title="关闭"><X size={20} /></button>
          </div>
        </div>

        <div className="drawer-body">
          {err && <div className="error-box mb-md">{err}</div>}
          <div className="drawer-top-grid">
            <div className="panel inner-panel">
              <h3 className="panel-subtitle">Agent 诊断与修改假设</h3>
              {run.signature && <div className="mb-sm"><span className="tag tag-purple">{run.signature}</span></div>}
              <div className="hypothesis-box">
                <div className="metric-caption mb-xs">核心假设 Hypothesis</div>
                {run.hypothesis || run.proposal?.hypothesis || '—'}
              </div>
              <div className="kv-stack text-sm mt-sm">
                <div><span className="muted">问题诊断：</span>{run.diagnosis || run.proposal?.diagnosis || '—'}</div>
                {run.proposal?.expected_metric && <div><span className="muted">预期指标：</span>{run.proposal.expected_metric}</div>}
                {run.proposal?.changed_files && run.proposal.changed_files.length > 0 && (
                  <div className="mt-xs">
                    <div className="muted text-xs mb-xs">修改文件（已通过白名单 diff 校验）：</div>
                    <div className="flex-wrap gap-xs">{run.proposal.changed_files.map((f) => <span key={f} className="tag tag-blue mono">{f}</span>)}</div>
                  </div>
                )}
              </div>
              {(run.rejection_reason || fb) && (
                <div className="reject-reason-box mt-sm">
                  <div className="text-red text-xs font-semibold mb-xs">门禁拒绝原因</div>
                  <div className="text-xs mb-xs">{run.rejection_reason || '未晋升'}</div>
                  {fb && <pre className="stderr-pre">{String(fb).slice(0, 3000)}</pre>}
                </div>
              )}
            </div>

            <div className="panel inner-panel">
              <h3 className="panel-subtitle">评估指标与测试状态</h3>
              <div className="metrics-4grid">
                <div className="mini-metric"><span className="muted">Dev 均分</span><b>{fmt(run.score_mean)}</b></div>
                <div className="mini-metric"><span className="muted">标准差</span><b>{fmt(run.score_std)}</b></div>
                <div className="mini-metric"><span className="muted">最差分</span><b>{fmt(run.score_worst, 0)}</b></div>
                <div className="mini-metric"><span className="muted">通关率</span><b>{fmtPct(run.success_rate)}</b></div>
                <div className="mini-metric"><span className="muted">超时率</span><b>{fmtPct(run.timeout_rate)}</b></div>
                <div className="mini-metric"><span className="muted">非法动作</span><b>0</b></div>
                <div className="mini-metric"><span className="muted">代码复杂度</span><b>{fmt(run.complexity_score, 2)}</b></div>
                <div className="mini-metric"><span className="muted">测试通过</span><b className={run.tests_passed ? 'text-green' : 'text-red'}>{run.tests_passed === null ? '未运行' : run.tests_passed ? '✓ 通过' : '✗ 未过'}</b></div>
              </div>
              {vd?.holdout && (
                <div className="holdout-detail-box mt-sm text-xs">
                  🔒 <b>封存 Holdout（仅操作员可见，从未发给 Agent）：</b>均分 {fmt(vd.holdout.score_mean)} · 成功率 {fmtPct(vd.holdout.success_rate)} · std {fmt(vd.holdout.score_std)}
                </div>
              )}
              {run.kpis && Object.keys(run.kpis).length > 0 && (
                <div className="mt-sm mb-xs flex-center wrap gap-sm text-xs">
                  {Object.entries(run.kpis).slice(0, 5).map(([k, v]) => <span key={k}><span className="muted">{kpiLabel(k, kpiLabels)}:</span> <b className="mono">{fmtKpi(k, Number(v))}</b></span>)}
                </div>
              )}
              <div className="mt-sm">
                <div className="text-xs muted mb-xs">失败原因分布</div>
                <FailureBars reasons={run.failure_reasons} />
              </div>
            </div>
          </div>

          <div className="seg-group mt-md mb-sm">
            <button className={`seg-btn ${tab === 'diff' ? 'active' : ''}`} onClick={() => setTab('diff')}>代码差异 Diff（相对父代）</button>
            <button className={`seg-btn ${tab === 'files' ? 'active' : ''}`} onClick={() => setTab('files')}>策略源码文件</button>
            <button className={`seg-btn ${tab === 'episodes' ? 'active' : ''}`} onClick={() => setTab('episodes')}>逐回合结果 ({run.episodes?.length || 0})</button>
          </div>

          {tab === 'diff' && (
            <div>
              <div className="muted text-xs mb-xs mono">{vd?.diff_stat || '加载 diff 中…'}</div>
              {vd ? <DiffView diff={vd.diff} maxHeight={520} /> : <div className="panel muted">加载中…</div>}
            </div>
          )}

          {tab === 'files' && vd && (
            <div>
              <div className="editor-tabs mb-xs flex-wrap">
                {Object.keys(vd.files).map((f) => (
                  <button key={f} className={`editor-tab ${activeFile === f ? 'active' : ''}`} onClick={() => setActiveFile(f)}>{f}</button>
                ))}
              </div>
              <pre className="code-viewer">{vd.files[activeFile] || ''}</pre>
            </div>
          )}

          {tab === 'episodes' && (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Seed</th><th>得分</th><th>结果</th><th>消除砖块</th><th>步数</th><th>方向翻转</th><th>回放</th></tr></thead>
                <tbody>
                  {(run.episodes || []).map((ep) => (
                    <tr key={ep.seed}>
                      <td className="mono">{ep.seed}</td>
                      <td className="mono font-semibold">{ep.score}</td>
                      <td>{reasonLabel(ep.termination_reason)}</td>
                      <td className="mono">{ep.bricks_cleared}</td>
                      <td className="mono">{ep.steps}</td>
                      <td className="mono">{ep.direction_flips}</td>
                      <td>
                        <button className="btn btn-ghost btn-xs" onClick={() => { onClose(); navigate(`/exp/${expId}?tab=replay&ref=${encodeURIComponent(run.policy_version)}`); }}>
                          播放此回合回放
                        </button>
                      </td>
                    </tr>
                  ))}
                  {!(run.episodes || []).length && <tr><td colSpan={7} className="muted text-center">该候选未进入回合评估阶段（可能在预检或测试阶段被拒）。</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

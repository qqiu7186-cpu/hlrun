import { useEffect, useMemo, useRef, useState } from 'react';
import { apiGet } from '../api';
import { RunRow, Trajectory } from '../types';
import { reasonClass, reasonLabel } from '../format';
import { ExternalLink, Pause, Play, RotateCcw, SkipBack, SkipForward, Columns2, Monitor } from 'lucide-react';

function drawFrame(canvas: HTMLCanvasElement | null, traj: Trajectory, idx: number) {
  if (!canvas || traj.frames.length === 0) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const scale = 2;
  if (canvas.width !== traj.width * scale || canvas.height !== traj.height * scale) {
    canvas.width = traj.width * scale;
    canvas.height = traj.height * scale;
  }
  ctx.save();
  ctx.scale(scale, scale);
  ctx.fillStyle = '#0b1324';
  ctx.fillRect(0, 0, traj.width, traj.height);

  ctx.strokeStyle = '#1e293b';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, 22);
  ctx.lineTo(traj.width, 22);
  ctx.stroke();

  const palette = ['#f87171', '#fb923c', '#facc15', '#4ade80', '#38bdf8', '#a78bfa'];
  const safeIdx = Math.min(Math.max(0, idx), traj.frames.length - 1);
  const frame = traj.frames[safeIdx];
  for (const i of frame.bricks) {
    const b = traj.initial_bricks[i];
    if (!b) continue;
    ctx.fillStyle = palette[(b.row ?? 0) % palette.length];
    ctx.beginPath();
    ctx.roundRect(b.x, b.y, b.w - 2, b.h - 2, 2.5);
    ctx.fill();
  }

  ctx.fillStyle = '#e2e8f0';
  ctx.beginPath();
  ctx.roundRect(frame.paddle, traj.paddle_y, traj.paddle_width, traj.paddle_height, 3);
  ctx.fill();

  ctx.shadowColor = '#38bdf8';
  ctx.shadowBlur = 8;
  ctx.fillStyle = '#ffffff';
  ctx.beginPath();
  ctx.arc(frame.ball[0], frame.ball[1], traj.ball_radius, 0, Math.PI * 2);
  ctx.fill();
  ctx.shadowBlur = 0;

  ctx.fillStyle = '#94a3b8';
  ctx.font = '10px ui-monospace, monospace';
  ctx.fillText(`STEP ${frame.step}   SCORE ${frame.score}`, 8, 14);
  ctx.fillText(`bricks ${frame.bricks.length}`, traj.width - 74, 14);
  ctx.restore();
}

function TrajectoryBoard({
  expId,
  label,
  run,
  seed,
  frameIdx,
  traj,
  error,
  showEvents,
  onSeek,
}: {
  expId: string;
  label?: string;
  run?: RunRow;
  seed?: number;
  frameIdx: number;
  traj: Trajectory | null;
  error?: string | null;
  showEvents?: boolean;
  onSeek?: (idx: number) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    if (traj) drawFrame(canvasRef.current, traj, frameIdx);
  }, [traj, frameIdx]);

  const ep = run?.episodes?.find((e) => e.seed === seed);
  const maxIdx = traj ? Math.max(0, traj.frames.length - 1) : 0;

  return (
    <div className="board-card">
      <div className="board-head">
        <div>
          {label && <span className="tag tag-slate mr-xs">{label}</span>}
          <b className="mono">{run?.policy_version || '—'}</b>
          <span className="muted text-xs"> · seed {seed ?? '—'}</span>
        </div>
        {ep && (
          <div className="flex-center gap-xs">
            <span className="tag tag-blue">score {ep.score}</span>
            <span className={`tag ${reasonClass(ep.termination_reason)}`}>{reasonLabel(ep.termination_reason)}</span>
          </div>
        )}
      </div>
      {traj ? (
        <>
          <div className="canvas-wrap"><canvas ref={canvasRef} className="breakout-canvas" /></div>
          {onSeek && (
            <div className="scrub-row">
              <input type="range" min={0} max={maxIdx} value={Math.min(frameIdx, maxIdx)} onChange={(e) => onSeek(parseInt(e.target.value, 10))} />
              <span className="mono text-xs nowrap">帧 {Math.min(frameIdx, maxIdx) + 1}/{traj.frames.length} · step {traj.frames[Math.min(frameIdx, maxIdx)]?.step}</span>
            </div>
          )}
        </>
      ) : (
        <div className="board-fallback">
          {error ? (
            <div className="text-center">
              <div className="text-amber text-sm mb-xs">该回合轨迹 JSON 不可用</div>
              <div className="muted text-xs mb-sm">{error}</div>
              {run && seed !== undefined && (
                <img
                  src={`/api/experiments/${encodeURIComponent(expId)}/runs/${encodeURIComponent(run.run_id)}/episodes/${seed}/final.png`}
                  alt="末帧截图"
                  style={{ maxWidth: '100%', borderRadius: 6 }}
                />
              )}
            </div>
          ) : (
            <span className="muted text-sm">正在加载轨迹…</span>
          )}
        </div>
      )}
      {showEvents && ep?.events && ep.events.length > 0 && (
        <div className="events-strip">
          <div className="text-xs muted mb-xs">关键物理事件（点击跳帧）：</div>
          <div className="flex-wrap gap-xs">
            {ep.events.slice(-16).map((ev, i) => {
              let target = 0;
              if (traj) {
                target = traj.frames.findIndex((f) => f.step >= ev.step);
                if (target < 0) target = maxIdx;
              }
              return (
                <button key={i} className="chip chip-sm" title={`step ${ev.step}`} onClick={() => onSeek?.(target)}>
                  {ev.type === 'paddle_bounce' ? '接球' : ev.type === 'wall_bounce' ? '墙反弹' : '击砖'} @{ev.step}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

export function ReplayPanel({ expId, runs, initialRef, expRoot }: { expId: string; runs: RunRow[]; initialRef?: string; expRoot?: string }) {
  void expRoot;
  const playableRuns = useMemo(() => runs.filter((r) => r.episodes && r.episodes.length > 0), [runs]);
  const options = useMemo(() => {
    const acceptedOrAll = playableRuns.filter((r) => r.accepted);
    return (acceptedOrAll.length >= 2 ? acceptedOrAll : playableRuns);
  }, [playableRuns]);

  const championVersion = useMemo(() => [...playableRuns].reverse().find((r) => r.accepted)?.policy_version || 'v1', [playableRuns]);

  const [mode, setMode] = useState<'single' | 'compare'>('single');
  const [refA, setRefA] = useState(initialRef || 'v1');
  const [refB, setRefB] = useState(championVersion);
  const [seed, setSeed] = useState<number | undefined>(undefined);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(1);
  const [loop, setLoop] = useState(true);
  const [frameIdx, setFrameIdx] = useState(0);

  const [trajA, setTrajA] = useState<Trajectory | null>(null);
  const [trajB, setTrajB] = useState<Trajectory | null>(null);
  const [errA, setErrA] = useState<string | null>(null);
  const [errB, setErrB] = useState<string | null>(null);

  useEffect(() => {
    if (!playableRuns.length) return;
    const valid = playableRuns.some((r) => r.policy_version === refA);
    if (!valid) setRefA(initialRef && playableRuns.some((r) => r.policy_version === initialRef) ? initialRef : playableRuns[0].policy_version);
    if (!playableRuns.some((r) => r.policy_version === refB)) setRefB(championVersion);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playableRuns.length]);

  const runA = options.find((r) => r.policy_version === refA) || playableRuns.find((r) => r.policy_version === refA) || playableRuns[0];
  const runB = options.find((r) => r.policy_version === refB) || playableRuns.find((r) => r.policy_version === refB) || playableRuns[playableRuns.length - 1];

  useEffect(() => {
    const eps = runA?.episodes || [];
    if (eps.length && (seed === undefined || !eps.some((e) => e.seed === seed))) {
      const fail = eps.find((e) => !e.success);
      setSeed(fail ? fail.seed : eps[0].seed);
    }
  }, [runA, seed]);

  useEffect(() => {
    setFrameIdx(0);
    let active = true;
    setTrajA(null);
    setErrA(null);
    if (runA && seed !== undefined) {
      apiGet<Trajectory>(`/api/experiments/${encodeURIComponent(expId)}/runs/${encodeURIComponent(runA.run_id)}/episodes/${seed}/trajectory`)
        .then((t) => { if (active) setTrajA(t); })
        .catch((e) => { if (active) setErrA(e.message || String(e)); });
    }
    return () => { active = false; };
  }, [expId, runA?.run_id, seed]);

  useEffect(() => {
    let active = true;
    setTrajB(null);
    setErrB(null);
    if (mode === 'compare' && runB && seed !== undefined) {
      apiGet<Trajectory>(`/api/experiments/${encodeURIComponent(expId)}/runs/${encodeURIComponent(runB.run_id)}/episodes/${seed}/trajectory`)
        .then((t) => { if (active) setTrajB(t); })
        .catch((e) => { if (active) setErrB(e.message || String(e)); });
    }
    return () => { active = false; };
  }, [mode, expId, runB?.run_id, seed]);

  const maxLen = Math.max(trajA?.frames.length || 0, trajB?.frames.length || 0, 1);

  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setFrameIdx((prev) => {
        const next = prev + Math.max(1, Math.round(speed * 2));
        if (next >= maxLen) {
          if (loop) return 0;
          setPlaying(false);
          return maxLen - 1;
        }
        return next;
      });
    }, 50);
    return () => window.clearInterval(timer);
  }, [playing, speed, maxLen, loop]);

  const epA = runA?.episodes?.find((e) => e.seed === seed);
  const epB = runB?.episodes?.find((e) => e.seed === seed);

  return (
    <div>
      <div className="panel replay-controls-panel">
        <div className="flex-between wrap gap-md">
          <div className="seg-group">
            <button className={`seg-btn ${mode === 'single' ? 'active' : ''}`} onClick={() => setMode('single')}>
              <Monitor size={14} /> 单版本回放
            </button>
            <button className={`seg-btn ${mode === 'compare' ? 'active' : ''}`} onClick={() => setMode('compare')}>
              <Columns2 size={14} /> 新旧版本同步对比回放
            </button>
          </div>
          <div className="flex-center wrap gap-sm">
            <div className="field-inline">
              <label>{mode === 'single' ? '策略版本' : '左侧版本 A'}</label>
              <select value={refA} onChange={(e) => setRefA(e.target.value)}>
                {playableRuns.map((r) => (
                  <option key={r.run_id} value={r.policy_version}>
                    {r.policy_version}（均分 {r.score_mean ?? '—'}）
                  </option>
                ))}
              </select>
            </div>
            {mode === 'compare' && (
              <div className="field-inline">
                <label>右侧版本 B</label>
                <select value={refB} onChange={(e) => setRefB(e.target.value)}>
                  {playableRuns.map((r) => (
                    <option key={r.run_id} value={r.policy_version}>
                      {r.policy_version}（均分 {r.score_mean ?? '—'}）
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>
        </div>

        <div className="mt-md">
          <span className="muted text-xs">选择回合种子（红=漏球，黄=超时，绿=通关）：</span>
          <div className="flex-wrap gap-xs mt-xs">
            {(runA?.episodes || []).map((e) => (
              <button
                key={e.seed}
                className={`seed-chip ${reasonClass(e.termination_reason)} ${seed === e.seed ? 'selected' : ''}`}
                onClick={() => { setSeed(e.seed); setFrameIdx(0); }}
              >
                seed {e.seed} · {e.score}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-center wrap gap-sm mt-md player-bar">
          <button className="btn btn-primary btn-sm" onClick={() => setPlaying((p) => !p)}>
            {playing ? <Pause size={15} /> : <Play size={15} />} {playing ? '暂停' : '播放'}
          </button>
          <button className="btn btn-ghost btn-sm" onClick={() => { setPlaying(false); setFrameIdx(0); }}>
            <RotateCcw size={14} /> 重播
          </button>
          <button className="btn btn-ghost btn-sm" onClick={() => { setPlaying(false); setFrameIdx((i) => Math.max(0, i - 10)); }}>
            <SkipBack size={14} /> -10帧
          </button>
          <button className="btn btn-ghost btn-sm" onClick={() => { setPlaying(false); setFrameIdx((i) => Math.min(maxLen - 1, i + 10)); }}>
            +10帧 <SkipForward size={14} />
          </button>
          <div className="field-inline">
            <label>倍速</label>
            <select value={speed} onChange={(e) => setSpeed(parseFloat(e.target.value))}>
              <option value={0.5}>0.5x</option>
              <option value={1}>1x</option>
              <option value={2}>2x</option>
              <option value={4}>4x</option>
            </select>
          </div>
          <label className="checkbox-inline text-xs muted"><input type="checkbox" checked={loop} onChange={(e) => setLoop(e.target.checked)} /> 循环</label>
          <span className="muted text-xs mono ml-auto">同步帧 {frameIdx + 1}/{maxLen}</span>
          {runA && seed !== undefined && (
            <a className="link-inline text-xs" href={`/api/experiments/${encodeURIComponent(expId)}/runs/${encodeURIComponent(runA.run_id)}/html/${seed}`} target="_blank" rel="noreferrer">
              <ExternalLink size={12} /> 新窗口打开独立 HTML 回放
            </a>
          )}
        </div>
      </div>

      {mode === 'single' ? (
        <div style={{ maxWidth: 640, margin: '0 auto' }}>
          <TrajectoryBoard expId={expId} run={runA} seed={seed} frameIdx={frameIdx} traj={trajA} error={errA} showEvents onSeek={(i) => { setPlaying(false); setFrameIdx(i); }} />
        </div>
      ) : (
        <>
          <div className="compare-boards">
            <TrajectoryBoard expId={expId} label="版本 A" run={runA} seed={seed} frameIdx={frameIdx} traj={trajA} error={errA} />
            <TrajectoryBoard expId={expId} label="版本 B" run={runB} seed={seed} frameIdx={frameIdx} traj={trajB} error={errB} />
          </div>
          {epA && epB && (
            <div className="panel compact-banner mt-md">
              同一 seed {seed} 轨迹对比：A（{runA?.policy_version}）得分 <b className="text-blue">{epA.score}</b>（{reasonLabel(epA.termination_reason)}） · B（{runB?.policy_version}）得分{' '}
              <b className="text-green">{epB.score}</b>（{reasonLabel(epB.termination_reason)}） · 差值{' '}
              <b className={epB.score - epA.score >= 0 ? 'text-green' : 'text-red'}>{epB.score - epA.score >= 0 ? '+' : ''}{epB.score - epA.score}</b>
            </div>
          )}
        </>
      )}
    </div>
  );
}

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
  ctx.fillStyle = '#f8f9fa';
  ctx.fillRect(0, 0, traj.width, traj.height);

  ctx.strokeStyle = '#dee2e6';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, 22);
  ctx.lineTo(traj.width, 22);
  ctx.stroke();

  const palette = ['#e05252', '#ef8b3a', '#e5b80b', '#34a853', '#0066cc'];
  const safeIdx = Math.min(Math.max(0, idx), traj.frames.length - 1);
  const frame = traj.frames[safeIdx];
  const bricks = frame.bricks || [];
  for (const i of bricks) {
    const b = traj.initial_bricks?.[i];
    if (!b) continue;
    ctx.fillStyle = palette[(b.row ?? 0) % palette.length];
    ctx.beginPath();
    ctx.roundRect(b.x, b.y, b.w - 2, b.h - 2, 2.5);
    ctx.fill();
  }

  ctx.fillStyle = '#0066cc';
  ctx.beginPath();
  ctx.roundRect(frame.paddle ?? 0, traj.paddle_y ?? 278, traj.paddle_width ?? 58, traj.paddle_height ?? 10, 3);
  ctx.fill();

  ctx.shadowColor = 'rgba(0,0,0,0.15)';
  ctx.shadowBlur = 3;
  ctx.fillStyle = '#212529';
  ctx.beginPath();
  ctx.arc(frame.ball?.[0] ?? 200, frame.ball?.[1] ?? 150, traj.ball_radius ?? 5, 0, Math.PI * 2);
  ctx.fill();
  ctx.shadowBlur = 0;

  ctx.fillStyle = '#495057';
  ctx.font = '10px ui-monospace, monospace';
  ctx.fillText(`STEP ${frame.step}   SCORE ${frame.score}`, 8, 14);
  ctx.fillText(`bricks ${bricks.length}`, traj.width - 74, 14);
  ctx.restore();
}


const SERIES_COLORS = ['#0066cc', '#d9480f', '#2b8a3e', '#ae3ec9', '#e8590c', '#1098ad', '#5c940d'];

function numericSeriesKeys(traj: Trajectory): string[] {
  if (!traj.frames.length) return [];
  const first = traj.frames[0];
  return Object.keys(first).filter((k) => k !== 'step' && typeof first[k] === 'number').slice(0, 6);
}

function fmtAxis(v: number): string {
  const a = Math.abs(v);
  if (a >= 1000) return v.toFixed(0);
  if (a >= 10) return v.toFixed(1);
  return v.toFixed(3);
}

function drawSubplot(
  ctx: CanvasRenderingContext2D, traj: Trajectory, key: string, color: string,
  idx: number, top: number, height: number, title: string,
) {
  const W = 640, padL = 64, padR = 18, padB = 20, padT = 20;
  const pw = W - padL - padR, ph = height - padT - padB;
  const n = traj.frames.length;
  let lo = Infinity, hi = -Infinity;
  for (const f of traj.frames) {
    const v = Number(f[key] ?? 0);
    if (v < lo) lo = v;
    if (v > hi) hi = v;
  }
  if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
  if (lo === hi) { lo -= 1; hi += 1; }
  ctx.strokeStyle = '#e4e7eb';
  ctx.lineWidth = 1;
  ctx.font = '11px ui-monospace, monospace';
  ctx.fillStyle = '#5f6874';
  for (let g = 0; g <= 2; g++) {
    const val = hi - ((hi - lo) * g) / 2;
    const y = top + padT + (ph * g) / 2;
    ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(W - padR, y); ctx.stroke();
    ctx.fillText(fmtAxis(val), 6, y + 4);
  }
  ctx.strokeStyle = color;
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  for (let i = 0; i < n; i++) {
    const v = Number(traj.frames[i][key] ?? 0);
    const x = padL + (n > 1 ? (i / (n - 1)) * pw : 0);
    const y = top + padT + ph - ((v - lo) / (hi - lo)) * ph;
    if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
  }
  ctx.stroke();

  const safeI = Math.min(Math.max(0, idx), n - 1);
  const cx = padL + (n > 1 ? (safeI / (n - 1)) * pw : 0);
  ctx.strokeStyle = '#868e96';
  ctx.setLineDash([3, 3]);
  ctx.beginPath(); ctx.moveTo(cx, top + padT); ctx.lineTo(cx, top + padT + ph); ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = '#212529';
  ctx.font = '12px sans-serif';
  ctx.fillText(title, padL + 6, top + 14);
  ctx.fillText(`step ${traj.frames[safeI]?.step ?? safeI}`, W - padR - 70, top + 14);
}

function drawFrameMetrics(canvas: HTMLCanvasElement | null, traj: Trajectory, idx: number, subKey: string) {
  if (!canvas || traj.frames.length === 0) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const W = 640, H = 360, dpr = 2;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr; canvas.height = H * dpr;
  }
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.fillStyle = '#f8f9fa';
  ctx.fillRect(0, 0, W, H);
  const topKey = traj.frames[0] && 'episode_return' in traj.frames[0] ? 'episode_return' : 'score';
  drawSubplot(ctx, traj, topKey, '#0066cc', idx, 4, 175, `累计指标：${topKey}`);
  drawSubplot(ctx, traj, subKey, '#d9480f', idx, 182, 170, `状态维度：${subKey}（步间曲线）`);
  ctx.restore();
}

function drawFrame3D(canvas: HTMLCanvasElement | null, traj: Trajectory, idx: number, yaw: number, pitch: number, zoom: number) {
  if (!canvas || traj.frames.length === 0) return;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  const W = 480;
  const H = 360;
  const dpr = 2;
  if (canvas.width !== W * dpr || canvas.height !== H * dpr) {
    canvas.width = W * dpr;
    canvas.height = H * dpr;
  }
  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.fillStyle = '#f8f9fa';
  ctx.fillRect(0, 0, W, H);

  const safeIdx = Math.min(Math.max(0, idx), traj.frames.length - 1);
  const frame = traj.frames[safeIdx];
  const tx = frame.torso?.[0] ?? 0;
  const ty = frame.torso?.[1] ?? 0;
  const scale = 110 * zoom;

  function project(x: number, y: number, z: number): [number, number, number] {
    const dx = x - tx, dy = y - ty, dz = z;
    const x1 = dx * Math.cos(yaw) - dy * Math.sin(yaw);
    const y1 = dx * Math.sin(yaw) + dy * Math.cos(yaw);
    const y2 = y1 * Math.cos(pitch) - dz * Math.sin(pitch);
    const z2 = y1 * Math.sin(pitch) + dz * Math.cos(pitch);
    const persp = 4.5 / Math.max(1.5, 4.5 + y2 * 0.25);
    return [W / 2 + x1 * scale * persp, H * 0.68 - z2 * scale * persp, persp];
  }

  // Ground grid centered on torso x,y
  ctx.strokeStyle = '#e3e6ea';
  ctx.lineWidth = 1;
  for (let g = -5; g <= 5; g++) {
    const a = project(tx + g * 0.35, ty - 2.2, 0);
    const b = project(tx + g * 0.35, ty + 2.2, 0);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    const c = project(tx - 2.2, ty + g * 0.35, 0);
    const d = project(tx + 2.2, ty + g * 0.35, 0);
    ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(d[0], d[1]); ctx.stroke();
  }

  // Start origin marker on ground
  const startFrame = traj.frames[0];
  const sx0 = startFrame.torso?.[0] ?? 0;
  const sy0 = startFrame.torso?.[1] ?? 0;
  const startP = project(sx0, sy0, 0.01);
  ctx.strokeStyle = '#64748b';
  ctx.beginPath(); ctx.arc(startP[0], startP[1], 5, 0, Math.PI * 2); ctx.stroke();

  // Walking path trace on ground
  ctx.strokeStyle = 'rgba(0, 102, 204, 0.65)';
  ctx.lineWidth = 2;
  ctx.beginPath();
  for (let i = 0; i <= safeIdx; i += 2) {
    const t = traj.frames[i].torso;
    if (!t) continue;
    const p = project(t[0], t[1], 0.01);
    if (i === 0) ctx.moveTo(p[0], p[1]); else ctx.lineTo(p[0], p[1]);
  }
  ctx.stroke();

  // Capsule segments (3D projected with depth shading)
  const segs = frame.segs || [];
  segs.forEach((s, i) => {
    const a = project(s[0], s[1], s[2]);
    const b = project(s[3], s[4], s[5]);
    const depth = (a[2] + b[2]) / 2;
    const legHue = [199, 142, 32, 280][Math.floor(i / 3) % 4];
    ctx.strokeStyle = `hsl(${legHue}, 82%, ${Math.round(34 + depth * 9)}%)`;
    ctx.lineWidth = Math.max(3, 6.5 * depth);
    ctx.lineCap = 'round';
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  });

  const torso = project(tx, ty, frame.torso?.[2] ?? 0.5);
  ctx.fillStyle = '#212529';
  ctx.shadowColor = 'rgba(0,0,0,0.12)';
  ctx.shadowBlur = 4;
  ctx.beginPath(); ctx.arc(torso[0], torso[1], 9 * torso[2], 0, Math.PI * 2); ctx.fill();
  ctx.shadowBlur = 0;

  ctx.fillStyle = '#495057';
  ctx.font = '10px ui-monospace, monospace';
  ctx.fillText(`STEP ${frame.step}  SCORE ${frame.score}  DIST ${(frame.dist ?? 0).toFixed(2)}m / 6.5m`, 10, 17);
  ctx.fillStyle = '#868e96';
  ctx.fillText('拖动画面旋转视角', W - 92, H - 10);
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
  yaw,
  pitch,
  zoom,
  onDragView,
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
  yaw: number;
  pitch: number;
  zoom: number;
  onDragView: (dyaw: number, dpitch: number) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const dragRef = useRef<{ x: number; y: number } | null>(null);

  const isMetrics = traj?.view_kind === 'metrics';
  const [subKey, setSubKey] = useState('s0');
  const availSubKeys = useMemo(() => {
    if (!traj || !traj.frames.length) return ['s0'];
    return numericSeriesKeys(traj).filter((k) => k !== 'score' && k !== 'episode_return');
  }, [traj]);
  const effSubKey = availSubKeys.includes(subKey) ? subKey : (availSubKeys[0] || 's0');
  useEffect(() => {
    if (!traj) return;
    if (traj.view_kind === '3d') drawFrame3D(canvasRef.current, traj, frameIdx, yaw, pitch, zoom);
    else if (traj.view_kind === 'metrics') drawFrameMetrics(canvasRef.current, traj, frameIdx, effSubKey);
    else drawFrame(canvasRef.current, traj, frameIdx);
  }, [traj, frameIdx, yaw, pitch, zoom, effSubKey]);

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
          <div className="canvas-wrap">
            <canvas
              ref={canvasRef}
              className="breakout-canvas"
              style={traj.view_kind === '3d' ? { cursor: 'grab', maxWidth: 660, aspectRatio: '4 / 3' } : isMetrics ? { cursor: onSeek ? 'crosshair' : 'default', maxWidth: 660, aspectRatio: '16 / 9' } : undefined}
              onMouseDown={(e) => {
                if (isMetrics) {
                  if (onSeek && traj.frames.length > 1) {
                    const rect = e.currentTarget.getBoundingClientRect();
                    const innerFrac = ((e.clientX - rect.left) / rect.width) * 640;
                    const frac = Math.min(1, Math.max(0, (innerFrac - 64) / (640 - 64 - 18)));
                    onSeek(Math.round(frac * (traj.frames.length - 1)));
                  }
                  return;
                }
                dragRef.current = { x: e.clientX, y: e.clientY };
              }}
              onMouseMove={(e) => {
                if (!isMetrics && dragRef.current) {
                  onDragView((e.clientX - dragRef.current.x) * 0.01, (e.clientY - dragRef.current.y) * 0.008);
                  dragRef.current = { x: e.clientX, y: e.clientY };
                }
              }}
              onMouseUp={() => { dragRef.current = null; }}
              onMouseLeave={() => { dragRef.current = null; }}
            />
          </div>
          {isMetrics && (
            <div style={{ padding: '4px 12px 0' }}>
              <div className="flex-center wrap gap-sm text-xs mb-xs">
                <span className="muted">切换下方子图状态维度：</span>
                {availSubKeys.map((k) => (
                  <button key={k} className={`btn btn-xs ${effSubKey === k ? 'btn-primary' : 'btn-ghost'}`} onClick={() => setSubKey(k)}>{k}</button>
                ))}
              </div>
              <div className="flex-center wrap gap-sm text-xs">
                {numericSeriesKeys(traj).map((k) => {
                  const safeI = Math.min(Math.max(0, frameIdx), traj.frames.length - 1);
                  const val = Number(traj.frames[safeI]?.[k] ?? 0);
                  return (
                    <span key={k} className="text-xs">
                      <span className="muted">{k}</span> <b className="mono text-ink">{val.toFixed(Math.abs(val) >= 100 ? 1 : 3)}</b>
                    </span>
                  );
                })}
              </div>
            </div>
          )}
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
  const [yaw, setYaw] = useState(0.55);
  const [pitch, setPitch] = useState(0.32);
  const [zoom, setZoom] = useState(1.0);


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
          <span className="muted text-xs">选择回合种子（红=失败/摔倒，黄=超时/未达目标，绿=成功）：</span>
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
          {trajA?.view_kind === '3d' && (
            <>
              <button className="btn btn-ghost btn-sm" onClick={() => { setYaw(0.55); setPitch(0.32); setZoom(1.0); }}>3D 视角复位</button>
              <div className="field-inline">
                <label>缩放</label>
                <input type="range" min={0.5} max={2.0} step={0.1} value={zoom} onChange={(e) => setZoom(parseFloat(e.target.value))} style={{ width: 70 }} />
              </div>
            </>
          )}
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
          <TrajectoryBoard expId={expId} run={runA} seed={seed} frameIdx={frameIdx} traj={trajA} error={errA} showEvents yaw={yaw} pitch={pitch} zoom={zoom} onDragView={(dy, dp) => { setYaw((y) => y + dy); setPitch((p) => Math.max(-0.3, Math.min(1.3, p + dp))); }} onSeek={(i) => { setPlaying(false); setFrameIdx(i); }} />
        </div>
      ) : (
        <>
          <div className="compare-boards">
            <TrajectoryBoard expId={expId} label="版本 A" run={runA} seed={seed} frameIdx={frameIdx} traj={trajA} error={errA} yaw={yaw} pitch={pitch} zoom={zoom} onDragView={(dy, dp) => { setYaw((y) => y + dy); setPitch((p) => Math.max(-0.3, Math.min(1.3, p + dp))); }} />
            <TrajectoryBoard expId={expId} label="版本 B" run={runB} seed={seed} frameIdx={frameIdx} traj={trajB} error={errB} yaw={yaw} pitch={pitch} zoom={zoom} onDragView={(dy, dp) => { setYaw((y) => y + dy); setPitch((p) => Math.max(-0.3, Math.min(1.3, p + dp))); }} />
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

from __future__ import annotations

import json
from pathlib import Path


def export_replay_html(trajectory_path: str | Path, output_path: str | Path, meta: dict | None = None) -> Path:
    """Build a standalone interactive HTML replay with no external assets."""
    data = json.loads(Path(trajectory_path).read_text(encoding="utf-8"))
    meta = meta or {}
    payload = json.dumps({"data": data, "meta": meta}, separators=(",", ":"))
    html = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>HL Replay</title>
<style>
body{margin:0;background:#0f121c;color:#e8ecf4;font:14px system-ui,sans-serif;display:flex;flex-direction:column;align-items:center}
h2{margin:14px 0 6px;font-weight:600}#bar{display:flex;gap:10px;align-items:center;margin:8px}
button{background:#2563eb;color:white;border:0;border-radius:6px;padding:6px 14px;cursor:pointer}
input[type=range]{width:420px}canvas{border:1px solid #2b3448;border-radius:8px;background:#0e1220}
.meta{color:#9aa7bd;max-width:640px;margin-bottom:12px}
</style></head><body>
<h2 id="title">Heuristic System Replay</h2>
<div id="bar"><button id="play">暂停</button><button id="restart">重播</button>
<label>速度 <select id="speed"><option value="0.5">0.5x</option><option value="1" selected>1x</option><option value="2">2x</option><option value="4">4x</option></select></label>
<input id="seek" type="range" min="0" value="0"><span id="frameLabel"></span></div>
<canvas id="cv"></canvas><div class="meta" id="meta"></div>
<script>
const payload = __PAYLOAD__;
const d = payload.data, m = payload.meta, cv = document.getElementById('cv'), ctx = cv.getContext('2d');
cv.width = 520; cv.height = 360;
document.getElementById('seek').max = d.frames.length - 1;
document.getElementById('title').textContent = `Seed ${d.seed} · ${d.termination_reason} · Score ${d.score}`;
document.getElementById('meta').textContent = (m.hypothesis ? `Hypothesis: ${m.hypothesis} · ` : '') + '拖动画面可旋转 3D 视角（3D 环境）';
let idx = 0, playing = true, last = 0, yaw = 0.6, pitch = 0.35, dragging = false, lx = 0, ly = 0;
cv.onmousedown = e => { dragging = true; lx = e.clientX; ly = e.clientY; };
window.onmouseup = () => { dragging = false; };
window.onmousemove = e => { if (dragging) { yaw += (e.clientX - lx) * 0.01; pitch = Math.max(-0.2, Math.min(1.2, pitch + (e.clientY - ly) * 0.008)); lx = e.clientX; ly = e.clientY; draw(); } };
function proj(x, y, z, cx, cy) {
  const dx = x - cx, dy = y - cy;
  const x1 = dx * Math.cos(yaw) - dy * Math.sin(yaw), y1 = dx * Math.sin(yaw) + dy * Math.cos(yaw);
  const z1 = z;
  const y2 = y1 * Math.cos(pitch) - z1 * Math.sin(pitch), z2 = y1 * Math.sin(pitch) + z1 * Math.cos(pitch);
  const scale = 150, persp = 4.5 / (4.5 + y2 * 0.3);
  return [260 + x1 * scale * persp, 230 - z2 * scale * persp, persp];
}
function draw3d(f) {
  ctx.fillStyle = '#0b1324'; ctx.fillRect(0, 0, 520, 360);
  const tx = f.torso[0], ty = f.torso[1];
  ctx.strokeStyle = '#1e293b'; ctx.lineWidth = 1;
  for (let g = -4; g <= 4; g++) {
    const a = proj(tx + g * 0.4, ty - 2, 0, tx, ty), b = proj(tx + g * 0.4, ty + 2, 0, tx, ty);
    ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    const c = proj(tx - 2, ty + g * 0.4, 0, tx, ty), e = proj(tx + 2, ty + g * 0.4, 0, tx, ty);
    ctx.beginPath(); ctx.moveTo(c[0], c[1]); ctx.lineTo(e[0], e[1]); ctx.stroke();
  }
  f.segs.forEach((s, i) => {
    const a = proj(s[0], s[1], s[2], tx, ty), b = proj(s[3], s[4], s[5], tx, ty);
    ctx.strokeStyle = 'hsl(' + ((i * 31) % 360) + ',75%,65%)'; ctx.lineWidth = 7 * ((a[2] + b[2]) / 2);
    ctx.lineCap = 'round'; ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
  });
  const t = proj(f.torso[0], f.torso[1], f.torso[2], tx, ty);
  ctx.fillStyle = '#f8fafc'; ctx.beginPath(); ctx.arc(t[0], t[1], 11 * t[2], 0, Math.PI * 2); ctx.fill();
  ctx.fillStyle = '#94a3b8'; ctx.font = '12px sans-serif'; ctx.fillText('step ' + f.step + '  score ' + f.score + '  dist ' + f.dist + 'm', 12, 20);
}

function drawSubplot(top, height, key, color, title) {
  const padL = 64, padR = 18, padT = 20, padB = 20, pw = 640-padL-padR, ph = height-padT-padB;
  let lo = Infinity, hi = -Infinity;
  d.frames.forEach(f => { const v = Number(f[key]||0); if (v<lo) lo=v; if (v>hi) hi=v; });
  if (lo === hi) { lo -= 1; hi += 1; }
  ctx.strokeStyle = '#e4e7eb'; ctx.lineWidth = 1; ctx.font = '11px monospace'; ctx.fillStyle = '#5f6874';
  for (let g=0; g<=2; g++) { const val = hi - (hi-lo)*g/2, y = top+padT+ph*g/2; ctx.beginPath(); ctx.moveTo(padL,y); ctx.lineTo(640-padR,y); ctx.stroke(); ctx.fillText(val.toFixed(Math.abs(val)>=10?1:3), 4, y+4); }
  ctx.strokeStyle = color; ctx.lineWidth = 1.8; ctx.beginPath();
  d.frames.forEach((f, i) => { const x = padL + (d.frames.length>1 ? i/(d.frames.length-1)*pw : 0), y = top+padT+ph-(Number(f[key]||0)-lo)/(hi-lo)*ph; if (i===0) ctx.moveTo(x,y); else ctx.lineTo(x,y); });
  ctx.stroke();
  const x = padL + (d.frames.length>1 ? idx/(d.frames.length-1)*pw : 0);
  ctx.strokeStyle = '#868e96'; ctx.setLineDash([3,3]); ctx.beginPath(); ctx.moveTo(x, top+padT); ctx.lineTo(x, top+padT+ph); ctx.stroke(); ctx.setLineDash([]);
  ctx.fillStyle = '#212529'; ctx.font = '12px sans-serif'; ctx.fillText(title, padL+6, top+14);
}
function drawMetrics() {
  cv.width = 640; cv.height = 360;
  ctx.fillStyle = '#f8f9fa'; ctx.fillRect(0, 0, 640, 360);
  const keys = Object.keys(d.frames[0] || {}).filter(k => k !== 'step' && k !== 'score' && k !== 'episode_return' && typeof d.frames[0][k] === 'number');
  const sub = keys.includes('s0') ? 's0' : (keys[0] || 'score');
  drawSubplot(4, 175, ('episode_return' in (d.frames[0]||{}) ? 'episode_return' : 'score'), '#0066cc', '累计指标');
  drawSubplot(182, 170, sub, '#d9480f', '状态维度: ' + sub);
}

const palette = ['#e74c3c','#e67e22','#f1c40f','#2ecc71','#3498db'];
function draw(){
  const f = d.frames[idx];
  if (d.view_kind === '3d') { draw3d(f); }
  else if (d.view_kind === 'metrics') { drawMetrics(); return; }
  else {
    ctx.fillStyle='#0e1220'; ctx.fillRect(0,0,520,360);
    ctx.save(); ctx.scale(520/d.width, 360/d.height);
    for(const i of f.bricks){const b=d.initial_bricks[i]; if(!b)continue; ctx.fillStyle=palette[b.row%palette.length]; ctx.fillRect(b.x,b.y,b.w-2,b.h-2);}
    ctx.fillStyle='#ecf0f1'; ctx.fillRect(f.paddle,d.paddle_y,d.paddle_width,d.paddle_height);
    ctx.beginPath(); ctx.arc(f.ball[0],f.ball[1],d.ball_radius,0,Math.PI*2); ctx.fillStyle='#ffffff'; ctx.fill();
    ctx.fillStyle='#9aa7bd'; ctx.font='12px sans-serif'; ctx.fillText('step '+f.step+' score '+f.score,10,18);
    ctx.restore();
  }
  document.getElementById('seek').value = idx;
  document.getElementById('frameLabel').textContent = `${idx+1}/${d.frames.length}`;
}
function tick(ts){
  const speed = parseFloat(document.getElementById('speed').value);
  if(playing && ts-last > 33/speed){ idx=(idx+1)%d.frames.length; last=ts; }
  draw(); requestAnimationFrame(tick);
}
document.getElementById('play').onclick=e=>{playing=!playing;e.target.textContent=playing?'暂停':'播放';};
document.getElementById('restart').onclick=()=>{idx=0;playing=true;};
document.getElementById('seek').oninput=e=>{idx=parseInt(e.target.value);playing=false;draw();};
requestAnimationFrame(tick);
</script></body></html>"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html.replace("__PAYLOAD__", payload), encoding="utf-8")
    return out

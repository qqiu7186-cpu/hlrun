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
cv.width = d.width; cv.height = d.height;
document.getElementById('seek').max = d.frames.length - 1;
document.getElementById('title').textContent = `Seed ${d.seed} · ${d.termination_reason} · Score ${d.score}`;
document.getElementById('meta').textContent = m.hypothesis ? `Hypothesis: ${m.hypothesis}` : `Frames: ${d.frames.length} · 策略轨迹与结果回放`;
let idx = 0, playing = true, last = 0;
const palette = ['#e74c3c','#e67e22','#f1c40f','#2ecc71','#3498db'];
function draw(){
  const f = d.frames[idx];
  ctx.fillStyle='#0e1220'; ctx.fillRect(0,0,d.width,d.height);
  for(const i of f.bricks){const b=d.initial_bricks[i]; if(!b)continue; ctx.fillStyle=palette[b.row%palette.length]; ctx.fillRect(b.x,b.y,b.w-2,b.h-2);}
  ctx.fillStyle='#ecf0f1'; ctx.fillRect(f.paddle,d.paddle_y,d.paddle_width,d.paddle_height);
  ctx.beginPath(); ctx.arc(f.ball[0],f.ball[1],d.ball_radius,0,Math.PI*2); ctx.fillStyle='#ffffff'; ctx.fill();
  ctx.fillStyle='#9aa7bd'; ctx.font='12px sans-serif'; ctx.fillText(`step ${f.step}  score ${f.score}`,10,18);
  document.getElementById('seek').value = idx;
  document.getElementById('frameLabel').textContent = `${idx+1}/${d.frames.length}`;
}
function tick(ts){
  const speed = parseFloat(document.getElementById('speed').value);
  if(playing && ts-last > 16.7/speed){ idx=(idx+1)%d.frames.length; last=ts; }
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

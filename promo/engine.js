// Deterministic canvas animation engine for HLRun promo (1920x1080 @ 30fps).
// Light editorial visual identity matching the HLRun web console.

const W = 1920, H = 1080;
const C = {
  bg: '#f8f9fa', surface: '#ffffff', ink: '#212529', body: '#3f4752', muted: '#5f6874',
  border: '#e2e6eb', soft: '#eef3f9', blue: '#0066cc', blueSoft: '#e7f1fc', blueLine: '#b7d4f7',
  green: '#1a7f37', greenSoft: '#e6f6ea', red: '#cf222e', redSoft: '#ffebe9', amber: '#b25e09', amberSoft: '#fff4e0',
  codeBg: '#f6f8fa', codeKey: '#0550ae', codeStr: '#0a3069', codeNum: '#0550ae', codeDim: '#6e7781',
};
const FONT_ZH = '"PingFang SC", "Hiragino Sans GB", "Helvetica Neue", sans-serif';
const FONT_MONO = '"SF Mono", Menlo, Consolas, monospace';

let IMGS = {};
window.initImages = async function () {
  const entries = Object.entries(window.IMAGE_DATA);
  await Promise.all(entries.map(([k, src]) => new Promise((resolve, reject) => {
    const im = new Image();
    im.onload = () => { IMGS[k] = im; resolve(); };
    im.onerror = reject;
    im.src = src;
  })));
  window.READY = true;
};

// ---------- Math / easing ----------
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const lerp = (a, b, t) => a + (b - a) * t;
const easeOut = t => { t = clamp(t); return 1 - Math.pow(1 - t, 3); };
const easeInOut = t => { t = clamp(t); return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2; };
const prog = (t, start, dur) => clamp((t - start) / dur);
const rev = (t, start, dur = 0.55) => easeOut(prog(t, start, dur));

// ---------- Canvas helpers ----------
function roundRect(ctx, x, y, w, h, r, fill, stroke, lineW = 1.5) {
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, r);
  if (fill) { ctx.fillStyle = fill; ctx.fill(); }
  if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lineW; ctx.stroke(); }
}

function card(ctx, x, y, w, h, r = 16, borderColor = C.border, fill = C.surface, shadow = true) {
  ctx.save();
  if (shadow) { ctx.shadowColor = 'rgba(33,37,41,0.06)'; ctx.shadowBlur = 26; ctx.shadowOffsetY = 10; }
  roundRect(ctx, x, y, w, h, r, fill, borderColor, 1.5);
  ctx.restore();
}

function txt(ctx, s, x, y, size, color = C.ink, weight = '400', align = 'left', font = FONT_ZH) {
  ctx.save();
  ctx.font = `${weight} ${size}px ${font}`;
  ctx.fillStyle = color;
  ctx.textAlign = align;
  ctx.textBaseline = 'alphabetic';
  ctx.fillText(s, x, y);
  ctx.restore();
}

function txtW(ctx, s, size, weight = '400', font = FONT_ZH) {
  ctx.save(); ctx.font = `${weight} ${size}px ${font}`;
  const w = ctx.measureText(s).width; ctx.restore(); return w;
}

function wrapText(ctx, s, x, y, maxW, lineH, size, color = C.muted, weight = '400') {
  ctx.save(); ctx.font = `${weight} ${size}px ${FONT_ZH}`;
  let line = '', yy = y;
  for (const ch of s) {
    if (ctx.measureText(line + ch).width > maxW && line) {
      txt(ctx, line, x, yy, size, color, weight);
      line = ch; yy += lineH;
    } else line += ch;
  }
  if (line) txt(ctx, line, x, yy, size, color, weight);
  ctx.restore();
  return yy;
}

function pill(ctx, label, x, y, bg = C.blueSoft, fg = C.blue, size = 21, weight = '600') {
  const padX = 18, h = size + 24;
  const w = txtW(ctx, label, size, weight) + padX * 2;
  roundRect(ctx, x, y, w, h, 8, bg, null);
  txt(ctx, label, x + padX, y + size + 9, size, fg, weight);
  return w;
}

function arrow(ctx, x1, y1, x2, y2, color = C.blueLine, width = 3) {
  ctx.save();
  ctx.strokeStyle = color; ctx.lineWidth = width; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
  const ang = Math.atan2(y2 - y1, x2 - x1), hs = 11;
  ctx.beginPath();
  ctx.moveTo(x2, y2);
  ctx.lineTo(x2 - hs * Math.cos(ang - 0.45), y2 - hs * Math.sin(ang - 0.45));
  ctx.lineTo(x2 - hs * Math.cos(ang + 0.45), y2 - hs * Math.sin(ang + 0.45));
  ctx.closePath(); ctx.fillStyle = color; ctx.fill();
  ctx.restore();
}

function slideFade(ctx, p, drawFn, dy = 28) {
  if (p <= 0) return;
  ctx.save();
  ctx.globalAlpha = clamp(p);
  ctx.translate(0, (1 - p) * dy);
  drawFn();
  ctx.restore();
}

function drawLogo(ctx, x, y, scale = 1, withText = true) {
  const s = 56 * scale;
  ctx.save();
  roundRect(ctx, x, y, s, s, 12 * scale, C.blue, null);
  txt(ctx, 'h', x + s * 0.5, y + s * 0.71, 36 * scale, '#ffffff', '700', 'center', FONT_ZH);
  if (withText) txt(ctx, 'hlrun', x + s + 16 * scale, y + s * 0.73, 42 * scale, C.ink, '700');
  ctx.restore();
}

function drawBackdrop(ctx) {
  ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
  // Subtle engineering grid, very low contrast
  ctx.strokeStyle = '#eff2f5'; ctx.lineWidth = 1;
  const g = 48;
  for (let x = 0; x <= W; x += g) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
  for (let y = 0; y <= H; y += g) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
}

function globalChrome(ctx, t, sceneIdx, totalDur, showHeader = true) {
  if (showHeader) {
    drawLogo(ctx, 80, 40, 0.55, true);
    txt(ctx, `0${sceneIdx} / 07`, W - 80, 78, 22, C.muted, '600', 'right', FONT_MONO);
  }
  // Bottom progress bar
  ctx.fillStyle = '#e6eaef'; ctx.fillRect(0, H - 6, W, 6);
  ctx.fillStyle = C.blue; ctx.fillRect(0, H - 6, W * clamp(t / totalDur), 6);
}

function sectionTitle(ctx, eyebrow, title) {
  txt(ctx, eyebrow, 100, 140, 23, C.blue, '700');
  txt(ctx, title, 100, 198, 46, C.ink, '700');
}

// ---------- S1: Hero hook ----------
function scene1(ctx, lt, dur) {
  drawBackdrop(ctx);
  // Decorative blue corner frame lines
  const p0 = rev(lt, 0.0, 0.8);
  ctx.save(); ctx.globalAlpha = 0.18 * p0;
  ctx.strokeStyle = C.blue; ctx.lineWidth = 2;
  ctx.strokeRect(70, 70, W - 140, H - 140);
  ctx.restore();

  // Top center logo mark
  const lp = easeOut(prog(lt, 0.1, 0.9));
  if (lp > 0) {
    ctx.save();
    ctx.translate(W / 2, 235); ctx.scale(0.7 + 0.3 * lp, 0.7 + 0.3 * lp); ctx.globalAlpha = lp;
    drawLogo(ctx, -140, -36, 1.3, true);
    ctx.restore();
  }

  // Main kinetic headline
  const h1 = rev(lt, 0.8, 0.8);
  const h2 = rev(lt, 1.45, 0.8);
  if (h1 > 0) {
    ctx.save(); ctx.globalAlpha = h1;
    txt(ctx, '不训练权重，', W / 2, 495 + (1 - h1) * 40, 96, C.ink, '700', 'center');
    ctx.restore();
  }
  if (h2 > 0) {
    ctx.save(); ctx.globalAlpha = h2;
    txt(ctx, '只进化代码。', W / 2, 615 + (1 - h2) * 40, 106, C.blue, '700', 'center');
    ctx.restore();
  }

  // Contrast strip: weights vs code
  const cp = rev(lt, 2.6, 0.7);
  if (cp > 0) {
    ctx.save(); ctx.globalAlpha = cp;
    const bw = 740, bx = (W - bw) / 2, by = 672;
    roundRect(ctx, bx, by, 310, 58, 10, '#f0f2f4', null);
    txt(ctx, '✗  反向传播调权重', bx + 155, by + 38, 24, C.muted, '600', 'center');
    arrow(ctx, bx + 335, by + 29, bx + 415, by + 29, C.blue, 3);
    roundRect(ctx, bx + 430, by, 310, 58, 10, C.blueSoft, C.blueLine);
    txt(ctx, '✓  改写代码与规则', bx + 430 + 155, by + 38, 24, C.blue, '700', 'center');
    ctx.restore();
  }

  // 3 value cards at bottom
  const items = [
    ['纯代码 Heuristic System', '策略规则 · 状态检测 · 测试 · memory'],
    ['真实 Coding Agent 驱动', '消化证据改代码，不背预设剧本'],
    ['零核心第三方依赖', '标准库沙盒与门禁，开箱即跑'],
  ];
  items.forEach((it, i) => {
    slideFade(ctx, rev(lt, 3.3 + i * 0.35, 0.7), () => {
      const x = 210 + i * 510, y = 805, w = 470, h = 135;
      card(ctx, x, y, w, h, 14);
      ctx.fillStyle = C.blue; ctx.fillRect(x, y + 24, 4, h - 48);
      txt(ctx, it[0], x + 28, y + 58, 28, C.ink, '700');
      txt(ctx, it[1], x + 28, y + 102, 21, C.muted, '400');
    });
  });

  const up = rev(lt, 4.2, 0.8);
  if (up > 0) {
    ctx.save(); ctx.globalAlpha = up;
    txt(ctx, 'github.com/qqiu7186-cpu/hlrun', W / 2, 1002, 24, C.muted, '500', 'center', FONT_MONO);
    ctx.restore();
  }
  globalChrome(ctx, lt, 1, window.TIMELINE.duration, false);
}

// ---------- S2: HL loop & HS repo ----------
function scene2(ctx, lt) {
  drawBackdrop(ctx);
  sectionTitle(ctx, '01 · 什么是 HEURISTIC LEARNING', '更新代码结构，而不是模型权重');

  const nodes = [
    { x: 110, y: 255, title: '① 沙盒评估', sub: 'dev 固定种子并行运行', sub2: '环境步数与超时隔离' },
    { x: 640, y: 255, title: '② 压缩证据包', sub: '指标 · 业务 KPI · 失败回放', sub2: '绝不含隐藏留出数值' },
    { x: 640, y: 655, title: '③ Coding Agent', sub: '读证据改规则、测试与记忆', sub2: '提出可证伪结构假设' },
    { x: 110, y: 655, title: '④ 多重门禁准入', sub: '单测 + 契约 + 硬约束 + 留出', sub2: '通过打 tag，失败回滚' },
  ];
  const nw = 430, nh = 178;

  // Loop arrows first (behind cards)
  const a0 = rev(lt, 0.3, 0.8);
  ctx.save(); ctx.globalAlpha = a0;
  arrow(ctx, 110 + nw + 10, 255 + nh / 2, 640 - 10, 255 + nh / 2, C.blue, 4);
  arrow(ctx, 640 + nw / 2, 255 + nh + 10, 640 + nw / 2, 655 - 10, C.blue, 4);
  arrow(ctx, 640 - 10, 655 + nh / 2, 110 + nw + 10, 655 + nh / 2, C.blue, 4);
  arrow(ctx, 110 + nw / 2, 655 - 10, 110 + nw / 2, 255 + nh + 10, C.blue, 4);

  // Traveling pulse dot around loop path
  const per = (nw + 100) + (655 - (255 + nh)) + (nw + 100) + (655 - (255 + nh));
  // approximate rectangular loop centerline
  const pts = [
    [110 + nw / 2, 255 + nh / 2], [640 + nw / 2, 255 + nh / 2],
    [640 + nw / 2, 655 + nh / 2], [110 + nw / 2, 655 + nh / 2], [110 + nw / 2, 255 + nh / 2],
  ];
  const segs = [1, 1, 1, 1];
  const phase = ((lt * 0.22) % 1) * 4;
  const si = Math.floor(phase), sf = phase - si;
  const dx = lerp(pts[si][0], pts[si + 1][0], sf), dy = lerp(pts[si][1], pts[si + 1][1], sf);
  // Center hub badge
  ctx.beginPath(); ctx.arc(590, 544, 86, 0, Math.PI * 2);
  ctx.fillStyle = C.blueSoft; ctx.fill();
  ctx.strokeStyle = C.blueLine; ctx.lineWidth = 2; ctx.stroke();
  txt(ctx, 'Heuristic', 590, 536, 24, C.blue, '700', 'center');
  txt(ctx, 'Learning', 590, 570, 24, C.blue, '700', 'center');
  ctx.restore();

  // Active node index follows traveling dot quadrant
  const activeIdx = si;
  nodes.forEach((n, i) => {
    const p = rev(lt, 0.1 + i * 0.18, 0.65);
    slideFade(ctx, p, () => {
      const isAct = activeIdx === i && lt > 0.8;
      card(ctx, n.x, n.y, nw, nh, 16, isAct ? C.blue : C.border, isAct ? '#f4f9ff' : C.surface);
      txt(ctx, n.title, n.x + 30, n.y + 60, 32, isAct ? C.blue : C.ink, '700');
      txt(ctx, n.sub, n.x + 30, n.y + 110, 23, C.body, '400');
      txt(ctx, n.sub2, n.x + 30, n.y + 146, 20, C.muted, '400');
    });
  });
  // Pulse dot drawn on top edge accent
  if (a0 > 0) {
    ctx.beginPath(); ctx.arc(dx, dy, 8, 0, Math.PI * 2);
    ctx.fillStyle = C.blue; ctx.fill();
  }

  // Honest rejection callout under left-bottom node
  slideFade(ctx, rev(lt, 4.2, 0.6), () => {
    roundRect(ctx, 110, 866, nw, 68, 12, C.redSoft, null);
    txt(ctx, '✗ 未过门禁候选：回滚并记入死胡同', 130, 909, 22, C.red, '600');
  });

  // Right: Heuristic System Git repo card
  slideFade(ctx, rev(lt, 0.4, 0.8), () => {
    const x = 1150, y = 245, w = 670, h = 690;
    card(ctx, x, y, w, h, 16);
    txt(ctx, 'Heuristic System 仓库', x + 34, y + 58, 30, C.ink, '700');
    pill(ctx, 'git DAG · 版本 tag', x + w - 235, y + 27, C.blueSoft, C.blue, 19);
    ctx.fillStyle = C.border; ctx.fillRect(x, y + 88, w, 1.5);

    const files = [
      ['policy.py', '策略入口 .act(obs)', '修改', C.blueSoft, C.blue],
      ['state_detector.py', '状态特征与检测', '扩展', C.soft, C.body],
      ['controller.py', '启发式与控制律', '核心改写', C.blue, '#ffffff'],
      ['config.yaml', '增益与阈值', '参数', C.soft, C.body],
      ['memory.md', '跨轮显式记忆', '持续维护', C.blueSoft, C.blue],
      ['tests/', '回归测试 + 探针脚本', '全绿', C.greenSoft, C.green],
    ];
    files.forEach((f, i) => {
      const fy = y + 112 + i * 68;
      if (f[0] === 'memory.md' || f[0] === 'controller.py') {
        roundRect(ctx, x + 20, fy - 8, w - 40, 62, 10, f[0] === 'memory.md' ? '#f2f8ff' : '#f8fbff', null);
      }
      // small file icon
      roundRect(ctx, x + 34, fy + 8, 22, 26, 4, '#e8eef6', null);
      txt(ctx, f[0], x + 70, fy + 32, 24, C.ink, '600', 'left', FONT_MONO);
      txt(ctx, f[1], x + 345, fy + 32, 21, C.muted, '400');
      // Draw positioned pill
      const pw = txtW(ctx, f[2], 18, '600') + 28;
      roundRect(ctx, x + w - pw - 28, fy + 2, pw, 38, 8, f[3], null);
      txt(ctx, f[2], x + w - pw - 14, fy + 27, 18, f[4], '600');
    });

    // Diff snippet
    const dx = x + 28, dy = y + 532, dw = w - 56, dh = 136;
    roundRect(ctx, dx, dy, dw, dh, 10, C.codeBg, C.border);
    roundRect(ctx, dx + 8, dy + 10, dw - 16, 52, 6, C.redSoft, null);
    txt(ctx, '-  act: 只看位置 x 的阈值规则', dx + 20, dy + 44, 21, C.red, '500', 'left', FONT_MONO);
    roundRect(ctx, dx + 8, dy + 72, dw - 16, 52, 6, C.greenSoft, null);
    txt(ctx, '+  u = 1.0x + 1.4v + 26.0θ + 4.5ω', dx + 20, dy + 106, 21, C.green, '600', 'left', FONT_MONO);
  });

  globalChrome(ctx, lt, 2, window.TIMELINE.duration);
}

// ---------- S3: Universal task_spec ----------
function scene3(ctx, lt) {
  drawBackdrop(ctx);
  sectionTitle(ctx, '02 · 领域无关的通用训练平台', '一份任务配置，接入你的任何环境');

  // Left code editor
  slideFade(ctx, rev(lt, 0.15, 0.7), () => {
    const x = 100, y = 240, w = 825, h = 720;
    card(ctx, x, y, w, h, 16);
    roundRect(ctx, x, y, w, 58, 16, C.codeBg, null);
    ctx.fillStyle = C.codeBg; ctx.fillRect(x, y + 40, w, 20);
    ['#ff5f57', '#febc2e', '#28c840'].forEach((c, i) => {
      ctx.beginPath(); ctx.arc(x + 28 + i * 22, y + 29, 6, 0, Math.PI * 2); ctx.fillStyle = c; ctx.fill();
    });
    txt(ctx, 'task_spec.json', x + 104, y + 37, 21, C.muted, '500', 'left', FONT_MONO);

    const lines = [
      [['{', C.codeDim]],
      [['  "env"', C.codeKey], [': ', C.codeDim], ['"gym:CartPole-v1"', C.codeStr], [',', C.codeDim]],
      [['  "fitness_metric"', C.codeKey], [': ', C.codeDim], ['"kpi_holding_cost"', C.codeStr], [',', C.codeDim]],
      [['  "direction"', C.codeKey], [': ', C.codeDim], ['"minimize"', C.codeStr], [',', C.codeDim]],
      [['  "success_min_return"', C.codeKey], [': ', C.codeDim], ['475', C.codeNum], [',', C.codeDim]],
      [['  "min_improvement_pct"', C.codeKey], [': ', C.codeDim], ['0.02', C.codeNum], [',', C.codeDim]],
      [['  "constraints"', C.codeKey], [': { ', C.codeDim], ['"kpi_fill_rate"', C.codeKey], [': ', C.codeDim], ['">=0.75"', C.codeStr], [' },', C.codeDim]],
      [['  "domain_prompt"', C.codeKey], [': ', C.codeDim], ['"领域背景与物理规律…"', C.codeStr], ['  ', C.codeDim]],
      [['}', C.codeDim]],
    ];
    lines.forEach((segs, li) => {
      const lp = prog(lt, 0.5 + li * 0.2, 0.35);
      if (lp <= 0) return;
      const ly = y + 120 + li * 60;
      ctx.save(); ctx.globalAlpha = lp;
      // Highlight minimize and constraints lines after reveal
      if (li === 3 && lt > 2.8) {
        roundRect(ctx, x + 20, ly - 38, w - 40, 50, 8, C.blueSoft, null);
      }
      if (li === 6 && lt > 3.5) {
        roundRect(ctx, x + 20, ly - 38, w - 40, 50, 8, C.greenSoft, null);
      }
      let cx = x + 30;
      for (const [str, col] of segs) {
        txt(ctx, str, cx, ly, 25, col, '600', 'left', FONT_MONO);
        cx += txtW(ctx, str, 25, '600', FONT_MONO);
      }
      ctx.restore();
    });

    // Two callout tags at bottom of code window
    slideFade(ctx, rev(lt, 2.8, 0.6), () => {
      roundRect(ctx, x + 26, y + 626, 370, 62, 10, C.blueSoft, null);
      txt(ctx, '最大化收益 / 最小化成本', x + 211, y + 666, 23, C.blue, '700', 'center');
    });
    slideFade(ctx, rev(lt, 3.4, 0.6), () => {
      roundRect(ctx, x + 418, y + 626, 380, 62, 10, C.greenSoft, null);
      txt(ctx, '业务硬约束一票否决', x + 418 + 190, y + 666, 23, C.green, '700', 'center');
    });
  });

  // Right 3 environment cards + connecting arrows
  const cards = [
    { tag: 'gym:<EnvID>', title: 'Gymnasium 生态', desc: '支持 Discrete 与 Box 动作空间', sub: '独立解释器沙盒运行，留出集 unseen 泛化', icon: 'G' },
    { tag: 'file.py:Class', title: '自定义 Python 插件', desc: '最小只需写 reset 和 step', sub: '业务 KPI 自动进入证据包与硬约束门禁', icon: 'P' },
    { tag: '内置开箱即用', title: '排产 · 3D 四足 · 2D', desc: 'dispatch 业务调度场景', sub: 'MuJoCo Ant 连续控制 · Breakout 经典基准', icon: 'B' },
  ];
  cards.forEach((c, i) => {
    const p = rev(lt, 0.9 + i * 0.55, 0.75);
    if (p <= 0) return;
    const y = 240 + i * 246, x = 1060, w = 760, h = 210;
    ctx.save();
    ctx.globalAlpha = p;
    ctx.translate((1 - p) * 70, 0);
    // connector arrow
    arrow(ctx, 932, 600, x - 12, y + h / 2, C.blueLine, 3);
    card(ctx, x, y, w, h, 16);
    roundRect(ctx, x + 28, y + 36, 62, 62, 14, C.blueSoft, null);
    txt(ctx, c.icon, x + 59, y + 80, 34, C.blue, '700', 'center', FONT_MONO);
    txt(ctx, c.title, x + 110, y + 62, 32, C.ink, '700');
    txt(ctx, c.tag, x + w - 30, y + 60, 22, C.blue, '600', 'right', FONT_MONO);
    ctx.fillStyle = C.border; ctx.fillRect(x + 28, y + 112, w - 56, 1);
    txt(ctx, c.desc, x + 30, y + 156, 25, C.body, '600');
    txt(ctx, c.sub, x + 30, y + 190, 21, C.muted, '400');
    ctx.restore();
  });

  globalChrome(ctx, lt, 3, window.TIMELINE.duration);
}

// ---------- CartPole physics drawing ----------
function drawCartpoleStage(ctx, x, y, w, h, frame, thetaLimit = 0.2095, isBad = false) {
  // ground / track area coordinates
  const trackCx = x + w / 2;
  const groundY = y + h - 68;
  // danger angle cone lines from pivot guide
  const halfSpan = w * 0.40; // x=±2.4 maps to ±halfSpan (position scale)
  const xPos = clamp(frame.x || 0, -2.4, 2.4);
  const cx = trackCx + (xPos / 2.4) * halfSpan;

  // track rails
  ctx.strokeStyle = '#cbd3dc'; ctx.lineWidth = 4;
  ctx.beginPath(); ctx.moveTo(x + 46, groundY); ctx.lineTo(x + w - 46, groundY); ctx.stroke();
  ctx.strokeStyle = '#e9edf1'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(x + 46, groundY + 8); ctx.lineTo(x + w - 46, groundY + 8); ctx.stroke();

  // Pivot point is cart top center: cart height 50, top at groundY - 50
  const pivotY = groundY - 50;
  // Danger lines at ±12°
  const L = 150;
  ctx.save();
  ctx.setLineDash([5, 6]); ctx.strokeStyle = isBad ? 'rgba(207,34,46,0.45)' : 'rgba(26,127,55,0.3)'; ctx.lineWidth = 1.8;
  for (const s of [-1, 1]) {
    const a = s * thetaLimit;
    ctx.beginPath(); ctx.moveTo(cx, pivotY);
    ctx.lineTo(cx + L * 1.25 * Math.sin(a), pivotY - L * 1.25 * Math.cos(a)); ctx.stroke();
  }
  ctx.restore();

  // Pole (drawn behind cart pivot circle)
  const theta = frame.theta || 0;
  const tipX = cx + L * Math.sin(theta), tipY = pivotY - L * Math.cos(theta);
  ctx.strokeStyle = Math.abs(theta) > thetaLimit ? C.red : (isBad ? C.body : C.ink);
  ctx.lineWidth = 13; ctx.lineCap = 'round';
  ctx.beginPath(); ctx.moveTo(cx, pivotY); ctx.lineTo(tipX, tipY); ctx.stroke();
  ctx.beginPath(); ctx.arc(tipX, tipY, 14, 0, Math.PI * 2); ctx.fillStyle = isBad ? '#495057' : C.blue; ctx.fill();

  // Cart body
  const cw = 118, ch = 48;
  ctx.save();
  ctx.shadowColor = 'rgba(0,0,0,0.1)'; ctx.shadowBlur = 10; ctx.shadowOffsetY = 4;
  roundRect(ctx, cx - cw / 2, groundY - ch, cw, ch, 8, isBad ? '#6c757d' : C.blue, null);
  ctx.restore();
  // Wheels
  for (const wx of [cx - 34, cx + 34]) {
    ctx.beginPath(); ctx.arc(wx, groundY, 13, 0, Math.PI * 2); ctx.fillStyle = '#212529'; ctx.fill();
    ctx.beginPath(); ctx.arc(wx, groundY, 5, 0, Math.PI * 2); ctx.fillStyle = '#adb5bd'; ctx.fill();
  }
  // pivot bolt
  ctx.beginPath(); ctx.arc(cx, pivotY + 4, 8, 0, Math.PI * 2); ctx.fillStyle = '#ffffff'; ctx.fill();
  ctx.beginPath(); ctx.arc(cx, pivotY + 4, 4, 0, Math.PI * 2); ctx.fillStyle = C.blue; ctx.fill();

  // Track boundary markers (-2.4m / +2.4m)
  txt(ctx, '−2.4m', x + 42, groundY + 34, 18, C.muted, '500', 'left', FONT_MONO);
  txt(ctx, '+2.4m', x + w - 42, groundY + 34, 18, C.muted, '500', 'right', FONT_MONO);
}

// ---------- S4: Gymnasium CartPole experiment ----------
function scene4(ctx, lt) {
  drawBackdrop(ctx);
  sectionTitle(ctx, '03 · 真实 LLM 实验（非预设剧本）', 'Gymnasium CartPole：从 9.5 分到满分 500');

  const v1 = window.ASSETS.v1, v2 = window.ASSETS.v2;
  // Left card: v1 baseline
  slideFade(ctx, rev(lt, 0.15, 0.6), () => {
    const x = 100, y = 232, w = 835, h = 418;
    card(ctx, x, y, w, h, 16);
    txt(ctx, 'v1 基线 · 位置阈值反馈', x + 28, y + 48, 27, C.ink, '700');
    txt(ctx, 'u = x 的简单线性规则', x + 28, y + 80, 20, C.muted, '400');

    // v1 cycle: 2.4s run + 1.2s fallen hold = 3.6s loop
    const cyc = lt % 3.8;
    const fprog = Math.min(1, cyc / 2.4);
    const idx = Math.min(v1.length - 1, Math.floor(fprog * (v1.length - 1)));
    // Sub-frame interpolation for smooth motion between sparse v1 frames
    const rawPos = fprog * (v1.length - 1);
    const i0 = Math.floor(rawPos), i1 = Math.min(v1.length - 1, i0 + 1), fr = rawPos - i0;
    const f0 = v1[i0], f1 = v1[i1];
    const interp = { x: lerp(f0.x, f1.x, fr), theta: lerp(f0.theta, f1.theta, fr) };
    const fallen = cyc >= 2.4;

    // Loop badge top right
    roundRect(ctx, x + w - 268, y + 26, 238, 44, 8, fallen ? C.redSoft : C.soft, null);
    txt(ctx, fallen ? '✗ early_termination 倒杆' : '● 运行中…', x + w - 149, y + 56, 19, fallen ? C.red : C.muted, '600', 'center');

    drawCartpoleStage(ctx, x + 10, y + 85, w - 20, h - 135, interp, 0.2095, false);
    ctx.fillStyle = C.border; ctx.fillRect(x + 24, y + h - 46, w - 48, 1);
    txt(ctx, `step ${interp ? Math.round(idx) : 0}`, x + 28, y + h - 14, 21, C.muted, '500', 'left', FONT_MONO);
    txt(ctx, `score  ${v1[idx].score.toFixed(0)}`, x + w - 28, y + h - 14, 24, fallen ? C.red : C.ink, '700', 'right', FONT_MONO);
  });

  // Right card: v2 champion
  slideFade(ctx, rev(lt, 0.3, 0.6), () => {
    const x = 985, y = 232, w = 835, h = 418;
    card(ctx, x, y, w, h, 16, C.blueLine);
    txt(ctx, 'v2 Champion · Agent 全状态反馈', x + 28, y + 48, 27, C.blue, '700');
    txt(ctx, 'u = 1.0x + 1.4v + 26.0θ + 4.5ω', x + 28, y + 80, 20, C.muted, '500', 'left', FONT_MONO);

    const fprog = easeOut(Math.min(1, lt / 6.5));
    const rawPos = fprog * (v2.length - 1);
    const i0 = Math.floor(rawPos), i1 = Math.min(v2.length - 1, i0 + 1), fr = rawPos - i0;
    const f0 = v2[i0], f1 = v2[i1];
    const interp = { x: lerp(f0.x, f1.x, fr), theta: lerp(f0.theta, f1.theta, fr) };
    const scoreVal = Math.round(lerp(f0.score, f1.score, fr));

    roundRect(ctx, x + w - 248, y + 26, 218, 44, 8, C.greenSoft, null);
    txt(ctx, scoreVal >= 500 ? '✓ 满分通关 500' : '● 平衡控制中…', x + w - 139, y + 56, 20, C.green, '700', 'center');

    drawCartpoleStage(ctx, x + 10, y + 85, w - 20, h - 135, interp, 0.2095, false);
    ctx.fillStyle = C.border; ctx.fillRect(x + 24, y + h - 46, w - 48, 1);
    txt(ctx, `step ${Math.round(rawPos)} / 500`, x + 28, y + h - 14, 21, C.muted, '500', 'left', FONT_MONO);
    txt(ctx, `score  ${scoreVal}`, x + w - 28, y + h - 14, 24, C.blue, '700', 'right', FONT_MONO);
  });

  // Bottom KPI strip
  slideFade(ctx, rev(lt, 0.8, 0.7), () => {
    const x = 100, y = 684, w = 1720, h = 190;
    card(ctx, x, y, w, h, 16, false ? C.blueLine : C.border);
    const cols = [x, x + 585, x + 1150];
    ctx.fillStyle = C.border;
    ctx.fillRect(cols[1], y + 28, 1.5, h - 56);
    ctx.fillRect(cols[2], y + 28, 1.5, h - 56);

    const countP = easeOut(prog(lt, 1.2, 4.5));
    const meanNow = lerp(9.5, 500, countP);
    txt(ctx, 'Dev 均分（固定种子）', cols[0] + 34, y + 48, 22, C.muted, '600');
    txt(ctx, `9.5 → `, cols[0] + 34, y + 126, 44, C.muted, '600');
    txt(ctx, meanNow.toFixed(1), cols[0] + 180, y + 132, 68, C.blue, '700');
    txt(ctx, `相对基线 +${(meanNow - 9.5).toFixed(1)}`, cols[0] + 34, y + 168, 20, C.green, '600');

    txt(ctx, '隐藏留出集（Agent 不可见种子）', cols[1] + 34, y + 48, 22, C.muted, '600');
    txt(ctx, countP > 0.5 ? '500.0' : lerp(9.3, 500, countP).toFixed(1), cols[1] + 34, y + 128, 62, C.green, '700');
    txt(ctx, `成功率 100% · 零提前倒杆`, cols[1] + 34, y + 168, 20, C.green, '600');

    txt(ctx, '3 轮自主维护方式', cols[2] + 34, y + 48, 22, C.muted, '600');
    const tags = [
      ['R1 structural · 晋升 v2', C.blueSoft, C.blue],
      ['R2 probe · 吸引域探针', C.soft, C.body],
      ['R3 memory · 沉淀规律', C.soft, C.body],
    ];
    tags.forEach((tg, ti) => {
      const yy = y + 72 + ti * 38;
      roundRect(ctx, cols[2] + 34, yy, 300, 31, 6, tg[1], null);
      txt(ctx, tg[0], cols[2] + 48, yy + 22, 18, tg[2], '600');
    });
  });

  // Bottom insight quote from memory.md
  slideFade(ctx, rev(lt, 2.4, 0.7), () => {
    roundRect(ctx, 100, 902, 1720, 88, 12, C.blueSoft, null);
    txt(ctx, 'Agent 写入 memory.md 的物理发现', 130, 936, 20, C.blue, '700');
    txt(ctx, '“角度主导恢复反馈；负位置权重会诱发耦合失稳，小幅正系数反而形成有界极限环。”', 130, 972, 24, C.ink, '500');
  });

  globalChrome(ctx, lt, 4, window.TIMELINE.duration);
}

// ---------- S5: Dispatch benchmark bars ----------
function drawCompareBar(ctx, x, y, maxW, pct, color, label, valText, animP) {
  txt(ctx, label, x, y + 26, 23, C.body, '600');
  const bx = x + 150, bw = maxW - 250;
  roundRect(ctx, bx, y + 4, bw, 34, 6, '#eef1f4', null);
  roundRect(ctx, bx, y + 4, bw * clamp(pct / 100) * animP, 34, 6, color, null);
  txt(ctx, valText, bx + bw + 14, y + 30, 24, color, '700', 'left', FONT_MONO);
}

function scene5(ctx, lt) {
  drawBackdrop(ctx);
  sectionTitle(ctx, '04 · 业务落地 · 工业排产调度', '五轮真实演化：旺季准时率 23.7% → 95.5%');

  // Lineage strip
  slideFade(ctx, rev(lt, 0.15, 0.6), () => {
    const x = 100, y = 226, w = 1720, h = 112;
    card(ctx, x, y, w, h, 14);
    const steps = [
      ['v1 FIFO', '均分 291', C.soft, C.body],
      ['v2 ATCS', '均分 15,255', C.blueSoft, C.blue],
      ['v3', '均分 15,818', C.blueSoft, C.blue],
      ['v4 Champion', '均分 16,356', C.blue, '#ffffff'],
    ];
    steps.forEach((s, i) => {
      const sx = x + 28 + i * 305, sy = y + 22;
      roundRect(ctx, sx, sy, 244, 68, 10, s[2], null);
      txt(ctx, s[0], sx + 16, sy + 30, 22, s[3], '700');
      txt(ctx, s[1], sx + 16, sy + 55, 18, s[3] === '#ffffff' ? '#e7f1fc' : C.muted, '500');
      if (i < steps.length - 1) arrow(ctx, sx + 252, sy + 34, sx + 290, sy + 34, C.blueLine, 3);
    });
    roundRect(ctx, x + w - 520, y + 22, 492, 68, 10, C.redSoft, null);
    txt(ctx, '✗ 另有 2 轮候选未过门槛', x + w - 500, y + 52, 21, C.red, '700');
    txt(ctx, '自动回滚并写入死胡同反馈', x + w - 500, y + 79, 19, C.red, '400');
  });

  const animP = easeOut(prog(lt, 0.9, 3.8));
  const twoCards = [
    {
      x: 100, title: '常规负载 · 50 个全新未见种子', sub: '种子区间 60000–60049（训练期从未使用）',
      fifoPct: 49.08, v4Pct: 97.76, fifoCol: '#8c959e',
      score1: '-2,385', score2: '+16,396', sr1: '20%', sr2: '100%',
    },
    {
      x: 990, title: '旺季超负载 · 30 个全新未见种子', sub: '种子区间 70000–70029 · 更高订单密度与更紧交期',
      fifoPct: 23.69, v4Pct: 95.54, fifoCol: C.red,
      score1: '-35,116', score2: '+19,174', sr1: '0%', sr2: '100%',
    },
  ];
  twoCards.forEach((c, ci) => {
    slideFade(ctx, rev(lt, 0.4 + ci * 0.3, 0.7), () => {
      const y = 368, w = 830, h = 545;
      card(ctx, c.x, y, w, h, 16, ci === 1 ? C.blueLine : C.border);
      txt(ctx, c.title, c.x + 32, y + 52, 30, C.ink, '700');
      txt(ctx, c.sub, c.x + 32, y + 88, 21, C.muted, '400');
      txt(ctx, '准时交付率对比', c.x + 32, y + 138, 22, C.blue, '700');

      drawCompareBar(ctx, c.x + 32, y + 162, w - 64, c.fifoPct, c.fifoCol, 'FIFO v1', `${c.fifoPct.toFixed(2)}%`, animP);
      drawCompareBar(ctx, c.x + 32, y + 224, w - 64, c.v4Pct, C.blue, 'LLM v4', `${c.v4Pct.toFixed(2)}%`, animP);

      ctx.fillStyle = C.border; ctx.fillRect(c.x + 32, y + 290, w - 64, 1.5);

      // Bottom 2 metrics inside card
      txt(ctx, '净收益均分', c.x + 32, y + 336, 21, C.muted, '600');
      txt(ctx, c.score1, c.x + 32, y + 388, 32, C.muted, '600', 'left', FONT_MONO);
      const s1w = txtW(ctx, c.score1, 32, '600', FONT_MONO);
      const ax1 = c.x + 32 + s1w + 18, ax2 = ax1 + 46;
      arrow(ctx, ax1, y + 376, ax2, y + 376, C.blue, 3);
      txt(ctx, c.score2, ax2 + 18, y + 390, 40, C.blue, '700', 'left', FONT_MONO);

      txt(ctx, '交付达标成功率', c.x + 32, y + 446, 21, C.muted, '600');
      txt(ctx, `${c.sr1}  →  `, c.x + 32, y + 506, 34, C.muted, '600');
      const greenPop = prog(lt, 2.4, 0.8);
      txt(ctx, c.sr2, c.x + 198, y + 510, 52 + (1 - easeOut(greenPop)) * 0 + easeOut(greenPop) * 4, C.green, '700');

      if (ci === 1) {
        // Highlight zero-to-hundred improvement tag
        slideFade(ctx, rev(lt, 2.6, 0.6), () => {
          pill(ctx, '30/30 全部达标', c.x + w - 250, y + 470, C.greenSoft, C.green, 20);
        });
      }
    });
  });

  // Hard constraint strip
  slideFade(ctx, rev(lt, 1.2, 0.7), () => {
    roundRect(ctx, 100, 942, 1720, 64, 12, C.soft, null);
    txt(ctx, '门禁规则：准时率 ≥ 35% 且非法动作 = 0（dev 与隐藏留出集双重硬校验） · 均分提升须达到设定门槛', W / 2, 983, 23, C.body, '500', 'center');
  });

  globalChrome(ctx, lt, 5, window.TIMELINE.duration);
}

// ---------- S6: Platform UI showcase ----------
function scene6(ctx, lt, dur) {
  drawBackdrop(ctx);
  txt(ctx, '05 · 完整 WEB 训练平台', 100, 80, 22, C.blue, '700');
  txt(ctx, '不只是命令行：可视化运维与演化全流程', 100, 134, 40, C.ink, '700');

  // Browser frame
  const bx = 90, by = 164, bw = 1740, bh = 764;
  card(ctx, bx, by, bw, bh, 14);
  const vy = by + 52, vh = bh - 52;
  // Strictly clip screenshots to viewport so they never cover the browser chrome bar
  ctx.save();
  ctx.beginPath(); ctx.rect(bx, vy, bw, vh); ctx.clip();

  // Crossfade 3 screenshots inside viewport with gentle Ken Burns motion
  const slides = [
    { im: IMGS.gym, label: '版本曲线 · KPI · 隐藏留出对比', off: 0 },
    { im: IMGS.ant3d, label: '3D MuJoCo 双版本并排骨骼回放', off: 115 },
    { im: IMGS.disp, label: '工业排产多轮晋升谱系', off: 0 },
  ];
  const segDur = dur / 3;
  const curIdx = Math.min(2, Math.floor(lt / segDur));
  const localT = lt - curIdx * segDur;

  const drawShot = (im, alpha, panP, baseOff) => {
    if (!im) return;
    ctx.save();
    ctx.globalAlpha = alpha;
    const dw = bw, dh = dw * (im.height / im.width);
    const maxPan = Math.min(0, vh - dh);
    const py = vy - (baseOff + 70 * easeInOut(clamp(panP)));
    const clampedPy = Math.max(vy + maxPan, Math.min(vy, py));
    ctx.drawImage(im, bx, clampedPy, dw, dh);
    ctx.restore();
  };

  for (let i = Math.max(0, curIdx - 1); i <= Math.min(2, curIdx); i++) {
    const st = i * segDur;
    const fadeIn = i === 0 ? 1 : prog(lt, st, 0.55);
    drawShot(slides[i].im, clamp(fadeIn), (lt - st) / segDur, slides[i].off);
  }
  // Dark-ink light pill caption top-right inside viewport (solid white, no glass blur)
  const cap = slides[curIdx].label;
  const cw = txtW(ctx, cap, 23, '600') + 56;
  roundRect(ctx, bx + 24, vy + vh - 72, cw, 52, 10, C.blue, null);
  txt(ctx, cap, bx + 52, vy + vh - 38, 23, '#ffffff', '600', 'left');
  ctx.restore();

  // Draw browser chrome bar on top of everything inside browser window
  ctx.save();
  ctx.beginPath(); ctx.roundRect(bx, by, bw, bh, 14); ctx.clip();
  ctx.fillStyle = '#eef1f4'; ctx.fillRect(bx, by, bw, 52);
  ctx.fillStyle = '#d8dee6'; ctx.fillRect(bx, vy, bw, 1.5);
  ['#ff5f57', '#febc2e', '#28c840'].forEach((c, i) => {
    ctx.beginPath(); ctx.arc(bx + 28 + i * 22, by + 26, 6.5, 0, Math.PI * 2); ctx.fillStyle = c; ctx.fill();
  });
  roundRect(ctx, bx + 540, by + 11, 660, 30, 8, '#ffffff', null);
  txt(ctx, 'http://127.0.0.1:8787/   ·   HLRun Console', bx + 870, by + 32, 16, C.muted, '500', 'center', FONT_MONO);
  ctx.restore();

  // Bottom feature chips
  const feats = ['SSE 实时进度', 'Git Diff 与一键回滚', '预算与 API 成本熔断', 'API 密钥零落盘', 'Docker 一键部署'];
  feats.forEach((f, i) => {
    slideFade(ctx, rev(lt, 0.3 + i * 0.5, 0.55), () => {
      const fw = 328, fx = 90 + i * 346, fy = 952;
      roundRect(ctx, fx, fy, fw, 62, 10, C.surface, C.border);
      ctx.beginPath(); ctx.arc(fx + 26, fy + 31, 5.5, 0, Math.PI * 2); ctx.fillStyle = C.blue; ctx.fill();
      txt(ctx, f, fx + 44, fy + 40, 22, C.ink, '600');
    });
  });
  globalChrome(ctx, lt, 6, window.TIMELINE.duration, false);
}

// ---------- S7: CTA end card ----------
function scene7(ctx, lt, dur) {
  drawBackdrop(ctx);
  drawLogo(ctx, W / 2 - 120, 118, 1.15, true);

  const hp = rev(lt, 0.2, 0.8);
  if (hp > 0) {
    ctx.save(); ctx.globalAlpha = hp;
    const a = '让', b = '好代码', c = '，自己长出来。';
    const s1 = txtW(ctx, a, 84, '700'), s2 = txtW(ctx, b, 84, '700'), s3 = txtW(ctx, c, 84, '700');
    let sx = (W - (s1 + s2 + s3)) / 2;
    txt(ctx, a, sx, 326, 84, C.ink, '700'); sx += s1;
    txt(ctx, b, sx, 326, 84, C.blue, '700'); sx += s2;
    txt(ctx, c, sx, 326, 84, C.ink, '700');
    ctx.restore();
  }
  txt(ctx, '通用启发式学习（Heuristic Learning）训练平台', W / 2, 386, 28, C.muted, '500', 'center');

  // Left URL card
  const p = rev(lt, 0.6, 0.8);
  slideFade(ctx, p, () => {
    const x = 230, y = 460, w = 1020, h = 420;
    card(ctx, x, y, w, h, 18, C.blueLine);
    txt(ctx, 'GitHub 开源仓库', x + 52, y + 62, 23, C.muted, '600');
    const url = 'github.com/qqiu7186-cpu/hlrun';
    txt(ctx, url, x + 52, y + 130, 42, C.blue, '700', 'left', FONT_MONO);
    const uw = txtW(ctx, url, 42, '700', FONT_MONO);
    ctx.fillStyle = C.blue; ctx.fillRect(x + 52, y + 146, uw * easeInOut(prog(lt, 1.1, 1.5)), 4);

    // Terminal command chip
    roundRect(ctx, x + 52, y + 190, w - 104, 80, 10, C.codeBg, C.border);
    txt(ctx, '$ ', x + 74, y + 241, 24, C.green, '700', 'left', FONT_MONO);
    txt(ctx, 'git clone https://github.com/qqiu7186-cpu/hlrun.git', x + 104, y + 241, 22, C.ink, '500', 'left', FONT_MONO);

    const tags = ['Apache-2.0 开源', 'Python ≥ 3.11', '核心零依赖'];
    tags.forEach((t, i) => pill(ctx, t, x + 52 + i * 260, y + 312, C.blueSoft, C.blue, 21));
  });

  // Right QR card
  slideFade(ctx, rev(lt, 0.8, 0.8), () => {
    const x = 1290, y = 460, w = 380, h = 420;
    card(ctx, x, y, w, h, 18);
    const mat = window.ASSETS.qr;
    const n = mat.length;
    const box = 270, quiet = 2;
    const cell = Math.floor(box / (n + quiet * 2));
    const size = cell * (n + quiet * 2);
    const ox = x + (w - size) / 2, oy = y + 34;
    ctx.fillStyle = '#ffffff'; ctx.fillRect(ox - 8, oy - 8, size + 16, size + 16);
    ctx.fillStyle = C.ink;
    for (let r = 0; r < n; r++) {
      for (let col = 0; col < n; col++) {
        if (mat[r][col]) ctx.fillRect(ox + (col + quiet) * cell, oy + (r + quiet) * cell, cell, cell);
      }
    }
    txt(ctx, '手机扫码直达仓库', x + w / 2, y + 366, 23, C.body, '600', 'center');
  });

  txt(ctx, '翁家翌《Learning Beyond Gradients》启发式学习理念 · 独立净室开源实现', W / 2, 972, 22, C.muted, '400', 'center');
  globalChrome(ctx, lt, 7, window.TIMELINE.duration, false);
}

// ---------- Master render entry ----------
window.renderFrame = function (t) {
  const canvas = document.getElementById('cv');
  const ctx = canvas.getContext('2d');
  ctx.clearRect(0, 0, W, H);
  const scenes = window.TIMELINE.scenes;
  const idx = scenes.findIndex(s => t >= s.start && t < s.end);
  const si = idx === -1 ? scenes.length - 1 : idx;
  const s = scenes[si];
  const lt = t - s.start;
  const dur = s.end - s.start;

  if (si === 0) scene1(ctx, lt, dur);
  else if (si === 1) scene2(ctx, lt, dur);
  else if (si === 2) scene3(ctx, lt, dur);
  else if (si === 3) scene4(ctx, lt, dur);
  else if (si === 4) scene5(ctx, lt, dur);
  else if (si === 5) scene6(ctx, lt, dur);
  else scene7(ctx, lt, dur);
};

window.renderCover = function () {
  scene1(document.getElementById('cv').getContext('2d'), 5.2, 9.13);
};

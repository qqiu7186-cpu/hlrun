import { chromium } from 'playwright-core';
import path from 'node:path';
import fs from 'node:fs';
import os from 'node:os';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '..', '..');
const baseUrl = process.env.HLRUN_WEB_URL || 'http://127.0.0.1:8787';
const chromePath = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const outDir = path.join(repoRoot, 'docs', 'screenshots');
fs.mkdirSync(outDir, { recursive: true });

function assert(cond, msg) {
  if (!cond) throw new Error(`Assertion failed: ${msg}`);
}

const ud = fs.mkdtempSync(path.join(os.tmpdir(), 'hlrun-3d-e2e-'));
const context = await chromium.launchPersistentContext(ud, {
  executablePath: chromePath,
  headless: true,
  viewport: { width: 1500, height: 980 },
  args: ['--no-sandbox', '--disable-crashpad', '--disable-background-timer-throttling', '--disable-renderer-backgrounding'],
});

try {
  const page = context.pages()[0] || (await context.newPage());
  const errors = [];
  page.on('pageerror', (e) => { errors.push(String(e)); console.error('PAGE ERR:', e.message); });

  // Overview with both 2D and 3D experiments
  await page.goto(`${baseUrl}/#/overview`, { waitUntil: 'networkidle' });
  await page.getByText('ant-embodied-3d').first().waitFor({ timeout: 15000 });
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(outDir, '10-overview-3d.png') });
  console.log('✓ 3D overview rendered with ant-embodied-3d card');

  // 3D experiment overview
  await page.goto(`${baseUrl}/#/exp/ant-embodied-3d?tab=overview`, { waitUntil: 'networkidle' });
  await page.getByText('Champion Dev 前进距离得分').waitFor();
  await page.waitForTimeout(700);
  await page.screenshot({ path: path.join(outDir, '11-ant-3d-overview.png') });
  console.log('✓ 3D experiment overview rendered');

  // 3D replay single: select v1 vs v3 side-by-side on a walkable seed and rotate camera by dragging
  await page.goto(`${baseUrl}/#/exp/ant-embodied-3d?tab=replay`, { waitUntil: 'networkidle' });
  await page.locator('canvas.breakout-canvas').first().waitFor({ timeout: 20000 });
  await page.getByRole('button', { name: /新旧版本同步对比回放/ }).click();
  await page.waitForFunction(() => document.querySelectorAll('canvas.breakout-canvas').length === 2);

  // Choose seed 3 (v3 reaches target_reached while v1 fails)
  const detail = await (await fetch(`${baseUrl}/api/experiments/ant-embodied-3d`)).json();
  const v1 = detail.runs.find((r) => r.policy_version === 'v1');
  const v3 = detail.runs.find((r) => r.policy_version === 'v3');
  const bestSeed = (v3.episodes.find((e) => e.success && v1.episodes.find((x) => x.seed === e.seed && !x.success)) || v3.episodes[0]).seed;
  await page.locator('.seed-chip', { hasText: `seed ${bestSeed} ` }).first().click();
  await page.waitForTimeout(300);

  // Advance to mid-stride pose (frame ~30) and pause
  await page.getByRole('button', { name: /暂停/ }).first().click().catch(() => {});
  for (let i = 0; i < 3; i++) await page.getByRole('button', { name: /\+10帧/ }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: path.join(outDir, '12-ant-3d-replay-compare.png') });

  // Test camera rotation interaction via mouse drag on right canvas and verify pixels change
  const canvas = page.locator('canvas.breakout-canvas').nth(1);
  const before = await canvas.evaluate((el) => el.toDataURL());
  const box = await canvas.boundingBox();
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 140, box.y + box.height / 2 - 30, { steps: 8 });
  await page.mouse.up();
  await page.waitForTimeout(200);
  const after = await canvas.evaluate((el) => el.toDataURL());
  assert(before !== after, 'Canvas pixels should change after dragging to rotate 3D camera');
  await page.screenshot({ path: path.join(outDir, '13-ant-3d-replay-rotated.png') });
  console.log(`✓ 3D side-by-side replay and camera rotation verified on seed ${bestSeed}`);

  // New experiment form env switch to ant
  await page.goto(`${baseUrl}/#/new`, { waitUntil: 'networkidle' });
  await page.getByRole('button', { name: '3D 四足 (MuJoCo Ant)' }).click();
  await page.getByText('8 维连续关节力矩向量').waitFor();
  await page.getByRole('button', { name: '自定义初始策略代码' }).click();
  await page.waitForFunction(() => {
    const ta = document.querySelector('.code-textarea');
    return ta && ta.value.includes('leg_hs');
  });
  const editorVal = await page.locator('.code-textarea').inputValue();
  assert(editorVal.includes('leg_hs'), 'Ant policy controller template loaded in custom editor');
  await page.getByRole('button', { name: '使用内置基线策略' }).click();
  const antExpName = 'web-ant-' + Math.random().toString(36).slice(2, 6);
  await page.getByRole('button', { name: '内置自检 Agent（预设剧本）' }).click();
  await page.getByPlaceholder(/ant-gait-01/).fill(antExpName);
  await page.locator('.form-row', { hasText: '最大进化轮数' }).locator('input').fill('3');
  await page.screenshot({ path: path.join(outDir, '14-new-ant-experiment-form.png') });
  await page.getByRole('button', { name: '创建实验并启动进化' }).click();
  await page.waitForURL(new RegExp('#/exp/' + antExpName + '.*tab=monitor'), { timeout: 60000 });
  const jobId = new URL(page.url().replace('#', '')).searchParams.get('job');
  const t0 = Date.now();
  let done = null;
  while (Date.now() - t0 < 120000) {
    const j = await (await fetch(`${baseUrl}/api/jobs/${jobId}`)).json();
    if (['succeeded', 'failed', 'cancelled'].includes(j.status)) { done = j; break; }
    await new Promise((r) => setTimeout(r, 600));
  }
  assert(done && done.status === 'succeeded', `web-ant-3d job status=${done?.status} err=${done?.error}`);
  assert(done.result?.champion_version === 'v3', `expected v3 champion, got ${done.result?.champion_version}`);
  await page.waitForFunction(() => (document.querySelector('.champion-inline')?.textContent || '').includes('v3'), null, { timeout: 20000 });
  console.log(`✓ Created ant experiment via web UI and evolved to v3 in ${((Date.now() - t0) / 1000).toFixed(1)}s`);

  assert(errors.length === 0, `JS errors: ${errors.join(' | ')}`);
  console.log('\nALL 3D BROWSER E2E CHECKS PASSED.');
} finally {
  await context.close();
  fs.rmSync(ud, { recursive: true, force: true });
}

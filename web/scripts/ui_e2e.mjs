/**
 * Real browser E2E smoke test for the HLRun Web platform.
 *
 * Usage (while `hlrun web --port 8787 --no-browser` is running):
 *   cd web && node scripts/ui_e2e.mjs
 *
 * Uses playwright-core with the locally installed Chrome binary (no browser
 * download) and an isolated temp profile, so it never touches user tabs.
 */
import { chromium } from 'playwright-core';
import path from 'node:path';
import fs from 'node:fs';
import os from 'node:os';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '..', '..');
const baseUrl = process.env.HLRUN_WEB_URL || 'http://127.0.0.1:8787';
const chromePath =
  process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const outDir = process.env.SCREENSHOT_DIR || path.join(repoRoot, 'docs', 'screenshots');
fs.mkdirSync(outDir, { recursive: true });

const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'hlrun-ui-e2e-profile-'));

function assert(cond, msg) {
  if (!cond) throw new Error(`Assertion failed: ${msg}`);
}

async function goHash(page, hash) {
  await page.evaluate((h) => { window.location.hash = h; }, hash.startsWith('#') ? hash : `#${hash}`);
}

async function waitJobDone(jobId, timeoutMs = 120000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    const res = await fetch(`${baseUrl}/api/jobs/${jobId}`);
    const job = await res.json();
    if (['succeeded', 'failed', 'cancelled', 'interrupted'].includes(job.status)) return job;
    await new Promise((r) => setTimeout(r, 600));
  }
  throw new Error(`Job ${jobId} did not finish within ${timeoutMs}ms`);
}

const context = await chromium.launchPersistentContext(userDataDir, {
  executablePath: chromePath,
  headless: true,
  viewport: { width: 1500, height: 980 },
  deviceScaleFactor: 1,
  args: [
    '--no-sandbox', '--disable-crashpad', '--disable-breakpad', '--no-first-run',
    '--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows',
  ],
});

const pageErrors = [];
try {
  const page = context.pages()[0] || (await context.newPage());
  page.on('pageerror', (err) => { pageErrors.push(String(err)); console.error('PAGE ERROR:', err.message); });

  // 1. Overview dashboard
  await page.goto(`${baseUrl}/#/overview`, { waitUntil: 'networkidle' });
  await page.locator('h1.page-title', { hasText: '实验' }).waitFor();
  await page.waitForTimeout(800);
  const bodyText = await page.locator('body').innerText();
  assert(bodyText.includes('hlrun'), 'Brand missing on overview');
  await page.screenshot({ path: path.join(outDir, '01-overview.png') });
  console.log('✓ 01 overview rendered');

  // 2. Create a new experiment through the actual form and watch it evolve
  const newExpName = 'web-ui-' + Math.random().toString(36).slice(2, 7);
  await goHash(page, '/new');
  await page.getByPlaceholder(/例如 breakout-exp-01/).waitFor();
  await page.getByRole('button', { name: '2D 打砖块', exact: true }).click();
  await page.getByRole('button', { name: '内置自检 Agent（预设剧本）' }).click();
  await page.getByPlaceholder(/例如 breakout-exp-01/).waitFor();
  await page.getByPlaceholder(/例如 breakout-exp-01/).fill(newExpName);
  await page.locator('.form-row', { hasText: '最大进化轮数' }).locator('input').fill('2');
  await page.screenshot({ path: path.join(outDir, '02-new-experiment-form.png') });
  await page.getByRole('button', { name: '创建实验并启动进化' }).click();

  // Wait for auto-jump to experiment monitor once experiment_id is created
  await page.waitForURL(new RegExp('#/exp/' + newExpName + '.*tab=monitor'), { timeout: 60000 });
  await page.waitForTimeout(1500);
  await page.screenshot({ path: path.join(outDir, '03-monitor-live.png') });
  console.log('✓ 02 created experiment via UI and auto-jumped to live monitor');

  const jobParam = new URL(page.url().replace('#', '')).searchParams.get('job');
  assert(jobParam, `job id not found in URL ${page.url()}`);
  const doneJob = await waitJobDone(jobParam, 150000);
  assert(doneJob.status === 'succeeded', `create_and_evolve job status ${doneJob.status}: ${doneJob.error || ''}`);
  await page.waitForFunction(() => (document.querySelector('.champion-inline')?.textContent || '').includes('v2'), null, { timeout: 30000 });
  const monText = await page.locator('body').innerText();
  assert(monText.includes('v2'), 'UI did not show v2 promotion after job succeeded');
  console.log(`✓ 03 live evolution job finished via UI -> champion ${doneJob.result?.champion_version}`);

  // 3. Cancellation button on a slow command-agent job from the monitor tab
  await page.getByRole('button', { name: '外部 Coding Agent' }).click();
  await page.locator('.form-row', { hasText: 'Agent 命令' }).locator('input').fill("python3 -c \"import sys,time; sys.stdin.read(); time.sleep(40)\"");
  await page.getByRole('button', { name: '提交进化任务到队列' }).click();
  await page.waitForTimeout(2500);
  const slowJobs = await (await fetch(`${baseUrl}/api/jobs`)).json();
  const slowJob = slowJobs.jobs.find((j) => j.experiment_id === newExpName && j.status === 'running');
  assert(slowJob, 'Expected running slow command job to cancel');
  // Click a visible cancel button in the selected job panel
  const cancelBtn = page.locator('.monitor-right button', { hasText: '取消' }).first();
  await cancelBtn.waitFor({ timeout: 10000 });
  await cancelBtn.click();
  const cancelledJob = await waitJobDone(slowJob.job_id, 15000);
  assert(cancelledJob.status === 'cancelled', `expected cancelled job, got ${cancelledJob.status}`);
  console.log(`✓ 04 UI cancel button killed running agent job in ${Math.round(cancelledJob.duration_sec || 0)}s`);

  // 4. Rich experiment overview + version drawer + diff + compare + replay
  await goHash(page, '/exp/hlrun-showcase?tab=overview');
  await page.getByText('得分演化曲线（dev 固定种子）').waitFor({ timeout: 15000 });
  await page.waitForTimeout(7200); // let transient toast notifications dismiss for clean screenshots
  await page.screenshot({ path: path.join(outDir, '04-experiment-overview.png') });
  console.log('✓ 05 experiment overview rendered');

  // Open version detail drawer on v2 (accepted structural row)
  const v2Row = page.locator('table.data-table tbody tr', { hasText: 'v2' }).first();
  await v2Row.click();
  await page.getByText('Agent 诊断与修改假设').waitFor();
  await page.waitForTimeout(500);
  await page.screenshot({ path: path.join(outDir, '05-version-drawer.png') });
  await page.getByRole('button', { name: '代码差异 Diff（相对父代）' }).click();
  await page.waitForTimeout(300);
  assert((await page.locator('.drawer .diff-container').innerText()).includes('predict_landing_x'), 'Diff view missing predictor code');
  await page.locator('button[title="关闭"]').click();
  console.log('✓ 06 version drawer and diff verified');

  // Compare tab
  await page.locator('.tab-bar .tab-btn', { hasText: '版本对比 Diff' }).click();
  await page.getByText('逐种子得分与终止原因对比').waitFor();
  await page.waitForFunction(() => {
    const vals = Array.from(document.querySelectorAll('.panel select')).map((el) => el.value);
    return vals.length === 2 && vals[0] !== vals[1] && vals.includes('v1');
  });
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(outDir, '06-compare.png') });
  console.log('✓ 07 version compare rendered');

  // Replay tab: single and side-by-side compare
  await page.locator('.tab-bar .tab-btn', { hasText: '失败回放查看器' }).click();
  await page.locator('canvas.breakout-canvas').first().waitFor();
  await page.waitForTimeout(700);
  await page.getByRole('button', { name: /暂停/ }).first().click().catch(() => {});
  await page.screenshot({ path: path.join(outDir, '07-replay-single.png') });
  await page.getByRole('button', { name: /新旧版本同步对比回放/ }).click();
  await page.waitForFunction(() => document.querySelectorAll('canvas.breakout-canvas').length === 2);
  // Choose a seed where baseline v1 and champion v3 diverge so comparison visibly differs
  const showcaseDetail = await (await fetch(`${baseUrl}/api/experiments/hlrun-showcase`)).json();
  const v1Run = showcaseDetail.runs.find((r) => r.policy_version === 'v1');
  const v3Run = showcaseDetail.runs.find((r) => r.policy_version === 'v3');
  const divergentSeed = v1Run.episodes.find((e) => {
    const other = v3Run.episodes.find((x) => x.seed === e.seed);
    return other && other.score !== e.score;
  });
  if (divergentSeed) {
    await page.locator('.seed-chip', { hasText: `seed ${divergentSeed.seed} ` }).first().click();
  }
  await page.getByRole('button', { name: /暂停/ }).first().click().catch(() => {});
  for (let i = 0; i < 8; i++) await page.getByRole('button', { name: /\+10帧/ }).click();
  await page.waitForTimeout(300);
  await page.screenshot({ path: path.join(outDir, '08-replay-compare.png') });
  console.log('✓ 08 single and side-by-side canvas replays verified');

  // Jobs queue page
  await goHash(page, '/jobs');
  await page.getByText('任务队列与调度监控').waitFor();
  await page.waitForTimeout(600);
  await page.screenshot({ path: path.join(outDir, '09-jobs-queue.png') });
  console.log('✓ 09 jobs queue page rendered');

  assert(pageErrors.length === 0, `Uncaught browser JS errors: ${pageErrors.join(' | ')}`);
  console.log('\nALL BROWSER E2E CHECKS PASSED (0 uncaught page errors).');
} finally {
  await context.close();
  fs.rmSync(userDataDir, { recursive: true, force: true });
}

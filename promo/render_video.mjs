// Portable promo video renderer:
// Renders timeline frames with headless Chrome (Playwright) -> piped lossless PNG to ffmpeg
// in parallel slices, then concatenates and muxes promo/soundtrack.wav into hlrun_promo.mp4.
//
// Requirements:
//   - npm dependencies installed under ../web (cd web && npm ci)
//   - ffmpeg on PATH (or FFMPEG_PATH env var), with libx264 and aac encoders
//   - promo/soundtrack.wav generated beforehand (python3 promo/make_audio.py)
//
// Usage:
//   node promo/render_video.mjs

import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import fs from 'node:fs';
import path from 'node:path';
import { once } from 'node:events';

const ROOT = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(ROOT, '..');
const require = createRequire(path.join(REPO_ROOT, 'web/package.json'));
const { chromium } = require('playwright-core');

const FF = process.env.FFMPEG_PATH || 'ffmpeg';
const CHROME = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const tl = JSON.parse(fs.readFileSync(path.join(ROOT, 'timeline.json'), 'utf-8'));
const FPS = tl.fps;
const TOTAL = Math.round(tl.duration * FPS);
const WORKERS = Number(process.env.PROMO_WORKERS || 3);

const browser = await chromium.launch({
  executablePath: CHROME,
  headless: true,
  args: ['--no-sandbox', '--disable-crashpad', '--allow-file-access-from-files', '--force-color-profile=srgb'],
});

function makeSegmentEncoder(outPath) {
  const p = spawn(FF, [
    '-y', '-loglevel', 'error',
    '-f', 'image2pipe', '-vcodec', 'png', '-framerate', String(FPS), '-i', '-',
    '-c:v', 'libx264', '-preset', 'fast', '-crf', '18', '-pix_fmt', 'yuv420p',
    '-r', String(FPS), '-video_track_timescale', '30000',
    outPath,
  ], { stdio: ['pipe', 'ignore', 'pipe'] });
  let err = '';
  p.stderr.on('data', d => { err += d.toString(); });
  const done = new Promise((resolve, reject) => {
    p.on('close', code => (code === 0 ? resolve() : reject(new Error(`segment ffmpeg exit ${code}: ${err.slice(-1000)}`))));
  });
  return { p, done };
}

const t0 = Date.now();
const chunkSize = Math.ceil(TOTAL / WORKERS);
const segs = [];

async function renderSlice(w) {
  const startF = w * chunkSize;
  const endF = Math.min(TOTAL, startF + chunkSize);
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 1 });
  page.on('pageerror', e => console.error(`[w${w}] page error:`, e.message));
  await page.goto(`file://${path.join(ROOT, 'promo.html')}`);
  await page.waitForFunction(() => window.READY === true, null, { timeout: 30000 });
  await page.evaluate(() => document.fonts.ready);

  const segFile = path.join(ROOT, `seg_${w}.mp4`);
  const enc = makeSegmentEncoder(segFile);
  segs[w] = segFile;

  for (let f = startF; f < endF; f++) {
    const b64 = await page.evaluate(t => {
      window.renderFrame(t);
      const url = document.getElementById('cv').toDataURL('image/png');
      return url.slice(url.indexOf(',') + 1);
    }, f / FPS);
    const buf = Buffer.from(b64, 'base64');
    if (!enc.p.stdin.write(buf)) {
      await once(enc.p.stdin, 'drain');
    }
    if ((f - startF + 1) % 200 === 0) {
      console.log(`[w${w}] ${f - startF + 1}/${endF - startF} frames (${((Date.now() - t0) / 1000).toFixed(1)}s)`);
    }
  }
  enc.p.stdin.end();
  await enc.done;
  await page.close();
}

// Cover thumbnail
{
  const cp = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  await cp.goto(`file://${path.join(ROOT, 'promo.html')}`);
  await cp.waitForFunction(() => window.READY === true, null, { timeout: 30000 });
  await cp.evaluate(() => { window.renderCover(); });
  await cp.screenshot({ path: path.join(ROOT, 'hlrun_cover.png') });
  await cp.close();
}

await Promise.all(Array.from({ length: WORKERS }, (_, w) => renderSlice(w)));
await browser.close();

const concatFile = path.join(ROOT, 'concat.txt');
fs.writeFileSync(concatFile, segs.map(f => `file '${f}'`).join('\n') + '\n');

await new Promise((resolve, reject) => {
  const p = spawn(FF, [
    '-y', '-loglevel', 'error',
    '-f', 'concat', '-safe', '0', '-i', concatFile,
    '-i', path.join(ROOT, 'soundtrack.wav'),
    '-map', '0:v:0', '-map', '1:a:0',
    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
    '-movflags', '+faststart', '-shortest',
    path.join(ROOT, 'hlrun_promo.mp4'),
  ], { stdio: ['ignore', 'ignore', 'pipe'] });
  let err = '';
  p.stderr.on('data', d => { err += d.toString(); });
  p.on('close', code => (code === 0 ? resolve() : reject(new Error(`final mux exit ${code}: ${err}`))));
});

console.log(`DONE in ${((Date.now() - t0) / 1000).toFixed(1)}s -> ${path.join(ROOT, 'hlrun_promo.mp4')}`);

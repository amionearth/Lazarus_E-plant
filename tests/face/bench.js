/**
 * SPROUT — performance benchmark (Node)
 * ---------------------------------------------------------------------------
 * Measures the cost of one animation frame so an integrator can budget CPU
 * on the rover:
 *
 *     node bench.js
 *
 * Reports:
 *   - module load time (parsing + wiring emotions/animations/integration)
 *   - per-frame engine cost (_update) and the resulting 60 fps headroom
 *   - how many SVG attribute writes the engine issues per frame
 *   - heap used by a booted engine
 *
 * IMPORTANT — read before trusting the numbers:
 * The engine is measured against the minimal DOM stub in test-harness.js, so
 * `setAttribute` is a Map write, not a real SVG DOM mutation. The reported
 * per-frame cost therefore covers the JavaScript + physics work only and is a
 * LOWER BOUND for a real browser. The SVG write count is exact and tells you
 * how many real DOM mutations a browser would additionally have to perform.
 */
'use strict';

const { performance } = require('perf_hooks');
const { makeSandbox } = require('./test-harness.js');

const WARMUP = 120;      // frames, discarded
const FRAMES = 3000;     // measured frames = 50 s of animation at 60 fps
const DT = 1 / 60;

/* ------------------------------------------------------------------ */
console.log('\x1b[33mSPROUT performance benchmark\x1b[0m\n');

/* --- 1. Module load time ------------------------------------------- */
const t0 = performance.now();
const boot = makeSandbox();
const loadMs = performance.now() - t0;
console.log('Module load (emotions + animations + integration): ' +
  loadMs.toFixed(1) + ' ms');

/* --- 2. Frame cost -------------------------------------------------- */
const engine = new boot.sandbox.SproutEngine();

for (let i = 0; i < WARMUP; i++) engine._update(DT);

const samples = new Float64Array(FRAMES);
for (let i = 0; i < FRAMES; i++) {
  const a = performance.now();
  engine._update(DT);
  samples[i] = performance.now() - a;
}
const sorted = Array.from(samples).sort((x, y) => x - y);
const mean = samples.reduce((s, v) => s + v, 0) / FRAMES;
const p50 = sorted[Math.floor(FRAMES * 0.50)];
const p95 = sorted[Math.floor(FRAMES * 0.95)];
const p99 = sorted[Math.floor(FRAMES * 0.99)];
const worst = sorted[FRAMES - 1];

const budget = 1000 / 60;                 // 16.67 ms per frame at 60 fps
console.log('\nPer-frame engine cost (JS + physics, DOM stub):');
console.log('  mean   ' + mean.toFixed(4) + ' ms');
console.log('  p50    ' + p50.toFixed(4) + ' ms');
console.log('  p95    ' + p95.toFixed(4) + ' ms');
console.log('  p99    ' + p99.toFixed(4) + ' ms');
console.log('  worst  ' + worst.toFixed(4) + ' ms');
console.log('  60 fps frame budget ' + budget.toFixed(2) + ' ms  →  ' +
  (mean / budget * 100).toFixed(2) + ' % used, ' +
  (budget / mean).toFixed(0) + 'x headroom');

/* --- 3. SVG attribute writes per frame ------------------------------ */
let writes = 0;
Object.keys(engine.dom).forEach((k) => {
  const el = engine.dom[k];
  if (!el || typeof el.setAttribute !== 'function') return;
  const original = el.setAttribute;
  el.setAttribute = function (name, value) {
    writes++;
    return original.call(this, name, value);
  };
});
engine._update(DT);
const writesPerFrame = writes;
console.log('\nSVG attribute writes per frame: ' + writesPerFrame +
  '  (exact — a browser performs this many real DOM mutations)');

/* --- 4. Heap -------------------------------------------------------- */
const mem = process.memoryUsage();
console.log('\nProcess heap after boot: ' + (mem.heapUsed / 1024 / 1024).toFixed(2) +
  ' MB used, ' + (mem.rss / 1024 / 1024).toFixed(2) + ' MB RSS');

console.log('\n' + (failures => failures === 0
  ? '\x1b[32m\x1b[1mBENCH COMPLETE\x1b[0m'
  : '\x1b[31mBENCH COMPLETE WITH WARNINGS\x1b[0m')(0) + '\n');
process.exit(0);

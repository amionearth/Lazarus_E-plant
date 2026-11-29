/**
 * SPROUT — live backend check (Node + real FastAPI server)
 * ---------------------------------------------------------------------------
 * Starts the reference FastAPI backend (terminal_server.py --headless), connects
 * the REAL WebSocket client from integration.js to it, and verifies that every
 * documented message format travels Python -> browser and actually changes the
 * character. No mocks: this is the real socket, the real server, the real
 * engine.
 *
 *     node backend-check.js
 *
 * Requires: python with fastapi + uvicorn installed (pip install -r requirements.txt)
 * Exit code 0 = every check passed, 1 = at least one failure.
 */
'use strict';

const { spawn } = require('child_process');
const { makeSandbox } = require('./test-harness.js');

const PORT = Number(process.env.SPROUT_TEST_PORT || 8791);
const BASE = `http://127.0.0.1:${PORT}`;
const WS_URL = `ws://127.0.0.1:${PORT}/ws/sprout`;

let pass = 0;
let fail = 0;

const G = (t) => console.log('\n\x1b[33m' + t + '\x1b[0m');
function ok(name, cond, info) {
  if (cond) { pass++; console.log('  \x1b[32mPASS\x1b[0m ' + name); }
  else { fail++; console.log('  \x1b[31mFAIL\x1b[0m ' + name + (info ? '  \u2190 ' + info : '')); }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(fn, timeoutMs = 10000, step = 120) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    let value = null;
    try { value = await fn(); } catch (e) { value = null; }
    if (value) return value;
    await sleep(step);
  }
  return null;
}

async function getJSON(path) {
  const res = await fetch(BASE + path);
  return res.json();
}
async function postControl(payload) {
  const res = await fetch(BASE + '/control', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  return res.json();
}

(async function main() {
  /* ---------------------------------------------------------- */
  G('1. Starting the FastAPI backend');
  const server = spawn('python', ['terminal_server.py', '--headless', '--port', String(PORT)], {
    cwd: __dirname,
    stdio: ['ignore', 'pipe', 'pipe']
  });
  let serverLog = '';
  server.stdout.on('data', (b) => { serverLog += b.toString(); });
  server.stderr.on('data', (b) => { serverLog += b.toString(); });

  const healthy = await waitFor(async () => {
    const h = await getJSON('/health');
    return h && h.status === 'ok';
  }, 25000);
  ok('backend starts and answers /health', !!healthy, serverLog.slice(-400));
  if (!healthy) {
    console.log('\n\x1b[31mBackend did not start\x1b[0m\n' + serverLog.slice(-1200));
    try { server.kill(); } catch (e) { /* already gone */ }
    process.exit(1);
  }
  ok('backend reports no browsers yet', (await getJSON('/health')).connected_browsers === 0);

  /* ---------------------------------------------------------- */
  G('2. Browser connects over a real WebSocket');
  const boot = makeSandbox({ realSocket: true });
  const Sprout = boot.sandbox.Sprout;

  Sprout.connectServer(WS_URL);
  const connected = await waitFor(async () => {
    const h = await getJSON('/health');
    return h.connected_browsers === 1;
  }, 12000);
  ok('backend sees exactly one browser connected', !!connected,
    'clients=' + (await getJSON('/health')).connected_browsers);

  const handshake = await waitFor(async () => {
    const s = await getJSON('/state');
    const info = s.info || {};
    return (info.parameter_specs && Object.keys(info.parameter_specs).length) ? info : null;
  }, 12000);
  ok('client_ready handshake arrived', !!handshake, JSON.stringify((await getJSON('/state')).info || {}).slice(0, 200));
  if (handshake) {
    ok('handshake carries the parameter schema',
      Object.keys(handshake.parameter_specs).length >= 18,
      'got ' + Object.keys(handshake.parameter_specs).length);
    ok('handshake carries all 25 emotions',
      Array.isArray(handshake.emotions) && handshake.emotions.length === 25,
      'got ' + (handshake.emotions || []).length);
    ok('handshake carries the live state', !!handshake.state && handshake.state.emotion !== undefined);
  }

  /* ---------------------------------------------------------- */
  G('3. Commands travel Python -> browser and drive the character');
  await postControl({ type: 'emotion', emotion: 'happy' });
  ok('{"type":"emotion"} applied',
    !!(await waitFor(() => Sprout.getState().emotion === 'happy')),
    'emotion=' + Sprout.getState().emotion);

  await postControl({ type: 'emotion', emotion: 'sad', intensity: 0.8 });
  const sadState = await waitFor(() => {
    const s = Sprout.getState();
    return s.emotion === 'sad' ? s : null;
  });
  ok('{"type":"emotion"} with intensity applied',
    !!sadState && Math.abs(sadState.emotionIntensity - 0.8) < 1e-6,
    'intensity=' + (sadState && sadState.emotionIntensity));

  await postControl({ type: 'speech_start', emotion: 'excited', speakingIntensity: 0.9 });
  ok('{"type":"speech_start"} applied',
    !!(await waitFor(() => Sprout.getState().isSpeaking === true)),
    'speaking=' + Sprout.getState().isSpeaking);
  ok('{"type":"speech_start"} also switches the emotion',
    !!(await waitFor(() => Sprout.getState().emotion === 'excited')),
    'emotion=' + Sprout.getState().emotion);

  await postControl({ type: 'speech_end' });
  ok('{"type":"speech_end"} applied',
    !!(await waitFor(() => Sprout.getState().isSpeaking === false)),
    'speaking=' + Sprout.getState().isSpeaking);

  await postControl({ type: 'look', direction: 'left' });
  ok('{"type":"look","direction"} applied',
    !!(await waitFor(() => Sprout.getState().eyeX < 0)),
    'eyeX=' + Sprout.getState().eyeX);

  await postControl({ type: 'look', x: 0.5, y: -0.25 });
  const looked = await waitFor(() => {
    const s = Sprout.getState();
    return Math.abs(s.eyeX - 0.5) < 1e-6 ? s : null;
  });
  ok('{"type":"look",x,y} applied', !!looked && Math.abs(looked.eyeY + 0.25) < 1e-6,
    'eyeY=' + (looked && looked.eyeY));

  await postControl({ type: 'parameters', parameters: { bodyBounce: 1.1, leafSway: 0.8 } });
  const paramState = await waitFor(() => {
    const s = Sprout.getState();
    return Math.abs(s.bodyBounce - 1.1) < 1e-6 ? s : null;
  });
  ok('{"type":"parameters"} applied', !!paramState && Math.abs(paramState.leafSway - 0.8) < 1e-6,
    'leafSway=' + (paramState && paramState.leafSway));

  await postControl({ type: 'action', action: 'blink' });
  ok('{"type":"action","blink"} applied',
    !!(await waitFor(() => Sprout.getState().isBlinking === true)));

  await postControl({ type: 'action', action: 'reset' });
  ok('{"type":"action","reset"} applied',
    !!(await waitFor(() => Sprout.getState().emotion === 'idle')),
    'emotion=' + Sprout.getState().emotion);

  /* ---------------------------------------------------------- */
  G('4. A malformed frame must not drop the connection');
  const rogue = new WebSocket(WS_URL);
  await new Promise((resolve, reject) => {
    rogue.addEventListener('open', resolve, { once: true });
    rogue.addEventListener('error', reject, { once: true });
  });
  rogue.send('{not json at all');
  await sleep(400);
  ok('a malformed JSON frame does not close the socket', rogue.readyState === 1,
    'readyState=' + rogue.readyState);

  /* The protocol is one-way (server -> browser), so a bad frame from a
     client must not stop the server from commanding the character. */
  await postControl({ type: 'emotion', emotion: 'scared' });
  ok('the server still commands the character after a bad frame',
    !!(await waitFor(() => Sprout.getState().emotion === 'scared')),
    'emotion=' + Sprout.getState().emotion);
  ok('the rogue socket is still open', rogue.readyState === 1,
    'readyState=' + rogue.readyState);
  rogue.close();
  await sleep(200);

  /* ---------------------------------------------------------- */
  G('5. The backend sees the browser state');
  const state = await getJSON('/state');
  ok('backend received a state snapshot', !!state.info.state && state.info.state.emotion !== undefined,
    JSON.stringify(state.info && state.info.state || {}).slice(0, 160));
  ok('backend knows the browser is connected', state.connected_browsers === 1);

  /* ---------------------------------------------------------- */
  G('6. Teardown');
  Sprout.disconnectServer();
  const gone = await waitFor(async () => (await getJSON('/health')).connected_browsers === 0, 8000);
  ok('disconnect removes the browser from the backend', !!gone,
    'clients=' + (await getJSON('/health')).connected_browsers);

  try { server.kill(); } catch (e) { /* already gone */ }
  await sleep(400);

  console.log('\n' + (fail === 0
    ? '\x1b[32m\x1b[1mBACKEND OK\x1b[0m  ' + pass + ' passed'
    : '\x1b[31m\x1b[1m' + fail + ' CHECK(S) FAILED\x1b[0m  ' + pass + ' passed, ' + fail + ' failed'));
  process.exit(fail === 0 ? 0 : 1);
})().catch((err) => {
  console.error('\x1b[31mBackend check crashed:\x1b[0m', err);
  process.exit(1);
});

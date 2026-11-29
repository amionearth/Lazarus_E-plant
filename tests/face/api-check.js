/**
 * SPROUT — API & backend self-check (Node)
 * ---------------------------------------------------------------------------
 * Runs the whole public API, the emotion/parameter registry, the SVG rendering
 * path, the crossfade system and the FastAPI WebSocket message layer against a
 * minimal DOM stub — headlessly, with no browser and no dependencies:
 *
 *     node api-check.js
 *
 * Exit code 0 = every check passed, 1 = at least one failure.
 *
 * The stub lives in test-harness.js and is deliberately thin: it only
 * implements the DOM surface the engine actually touches, so if the engine
 * starts using a new DOM API this suite throws instead of silently passing.
 *
 * For the live end-to-end test against the real FastAPI backend, run:
 *     node backend-check.js
 */
'use strict';

const fs = require('fs');
const path = require('path');
const { makeSandbox } = require('./test-harness.js');

const boot = makeSandbox();
const { sandbox, frames, sockets, doc } = boot;
const Sprout = sandbox.Sprout;
const SproutEmotions = sandbox.SproutEmotions;

/* ==================================================================== */
/* Test harness                                                        */
/* ==================================================================== */
let pass = 0;
let fail = 0;
let group = '';

const G = (t) => { group = t; console.log('\n\x1b[33m' + t + '\x1b[0m'); };
function ok(name, cond, info) {
  if (cond) { pass++; console.log('  \x1b[32mPASS\x1b[0m ' + name); }
  else { fail++; console.log('  \x1b[31mFAIL\x1b[0m ' + name + (info ? '  \u2190 ' + info : '')); }
}
const el = (id) => doc.getElementById(id);
const attr = (id, a) => { const v = el(id).getAttribute(a); return v === null ? null : v; };
const num = (id, a) => parseFloat(el(id).getAttribute(a));
function rgbOf(id) {
  const m = /rgb\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*\)/.exec(attr(id, 'fill') || '');
  return m ? { r: +m[1], g: +m[2], b: +m[3] } : null;
}

/* ================================================================== */
G('1. Public API surface (window.Sprout)');
const REQUIRED = [
  'setEmotion', 'speak', 'stopSpeaking', 'setSpeaking', 'setSpeakingIntensity',
  'setIntensity', 'setAnimationSpeed', 'lookAt', 'blink', 'bounce', 'wobble',
  'setIdle', 'getState', 'on', 'off', 'setParameters', 'resetParameters',
  'setSpeakingSpeed', 'setMouthOpenness', 'setTransitionSpeed',
  'savePreset', 'restorePreset', 'attachAudioSource', 'detachAudioSource',
  'handleServerMessage', 'connectServer', 'disconnectServer', 'poke',
  'freezeAfter', 'resumeAnimation'
];
REQUIRED.forEach((fn) => ok('Sprout.' + fn + '()', typeof Sprout[fn] === 'function'));
ok('global setSpeaking(true/false)', typeof sandbox.setSpeaking === 'function');
ok('global setSpeakingIntensity(value)', typeof sandbox.setSpeakingIntensity === 'function');
ok('window.SproutEmotions registry exposed', !!SproutEmotions && !!SproutEmotions.EMOTIONS);
ok('window.SproutEngine class exposed', typeof sandbox.SproutEngine === 'function');

/* ================================================================== */
G('2. Emotion registry');
const names = Object.keys(SproutEmotions.EMOTIONS);
ok('25 emotions registered', names.length === 25, 'got ' + names.length);
const SPEC_ALL = ['happy', 'excited', 'laughing', 'sad', 'crying', 'angry', 'scared',
  'surprised', 'confused', 'sleepy', 'smug', 'disgusted', 'playful', 'thinking',
  'begging', 'listening', 'speaking', 'judging', 'lonely', 'dying', 'recovered',
  'greeting', 'sleeping', 'love', 'idle'];
const missing = SPEC_ALL.filter((n) => !SproutEmotions.EMOTIONS[n]);
ok('all 25 spec emotions exist', missing.length === 0, 'missing: ' + missing.join(', '));
ok('every emotion has label + mouthType + eyeMode + browMode + fx',
  names.every((n) => {
    const e = SproutEmotions.EMOTIONS[n];
    return e.label && e.mouthType && e.eyeMode && e.browMode && Array.isArray(e.fx);
  }));
ok('15 basic emotions + 10 robot states',
  names.filter((n) => SproutEmotions.EMOTIONS[n].category === 'basic').length === 15 &&
  names.filter((n) => SproutEmotions.EMOTIONS[n].category === 'robot').length === 10,
  'basic=' + names.filter((n) => SproutEmotions.EMOTIONS[n].category === 'basic').length +
  ' robot=' + names.filter((n) => SproutEmotions.EMOTIONS[n].category === 'robot').length);
ok('every emotion declares numeric parameters', names.every((n) => {
  const e = SproutEmotions.EMOTIONS[n];
  return typeof e.eyeScale === 'number' && typeof e.bodyBounce === 'number' &&
    typeof e.leafSway === 'number' && typeof e.cheekIntensity === 'number';
}));
const SPECS = Object.keys(SproutEmotions.PARAMETER_SPECS || {});
ok('18 numeric parameters declared',
  SPECS.filter((k) => SproutEmotions.PARAMETER_SPECS[k].type === 'number').length === 18,
  'got ' + SPECS.filter((k) => SproutEmotions.PARAMETER_SPECS[k].type === 'number').length);

/* ================================================================== */
G('3. Emotion switching (all 25 apply cleanly)');
const failed = [];
names.forEach((n) => {
  Sprout.setEmotion(n);
  if (Sprout.getState().emotion !== n) failed.push(n);
});
ok('all 25 emotions apply', failed.length === 0, 'failed: ' + failed.join(', '));
Sprout.setEmotion('thirsty');
ok('alias "thirsty" resolves to dying', Sprout.getState().emotion === 'dying', 'got ' + Sprout.getState().emotion);
Sprout.setEmotion('definitely-not-real');
ok('unknown emotion falls back to idle', Sprout.getState().emotion === 'idle');
ok('emotion registry is alias-resolvable', typeof SproutEmotions.resolveEmotionKey === 'function');

/* ================================================================== */
G('4. Event system');
const seen = [];
const off1 = Sprout.on('emotionChanged', (d) => seen.push('emotionChanged:' + d.emotion));
const off2 = Sprout.on('speakingStarted', () => seen.push('speakingStarted'));
const off3 = Sprout.on('speakingEnded', () => seen.push('speakingEnded'));
Sprout.setEmotion('happy');
Sprout.speak();
Sprout.stopSpeaking();
ok('emotionChanged fired', seen.includes('emotionChanged:happy'), seen.join(','));
ok('speakingStarted fired', seen.includes('speakingStarted'), seen.join(','));
ok('speakingEnded fired', seen.includes('speakingEnded'), seen.join(','));
off1(); off2(); off3();

/* A speech duration must be a real number. */
Sprout.speak({ duration: 3.5 });
frames(1, 16);
ok('speak() with a duration sets a speech timer', Sprout.getState().isSpeaking === true);
Sprout.stopSpeaking();

/* A non-numeric duration must never become NaN — NaN would silently disable
   the auto-stop and the mouth would talk forever. Probed on an isolated
   engine so the live DOM is untouched. */
const probe = makeSandbox();
const probeEngine = new probe.sandbox.SproutEngine();
probeEngine.speak({ duration: 'abc' });
ok('a non-numeric duration is rejected (not NaN)',
  Number.isFinite(probeEngine.speechDuration) && probeEngine.speechDuration === 0,
  'speechDuration=' + probeEngine.speechDuration);
probeEngine.speak({ duration: 0.25 });
ok('a numeric duration is accepted', probeEngine.speechDuration === 0.25,
  'speechDuration=' + probeEngine.speechDuration);
probeEngine.speak({ duration: -5 });
ok('a negative duration is rejected', probeEngine.speechDuration === 0,
  'speechDuration=' + probeEngine.speechDuration);
const before = seen.length;
Sprout.setEmotion('sad');
ok('off() removes the listener', seen.length === before);
const off4 = Sprout.on('emotionChanged', () => seen.push('late'));
ok('on() returns an unsubscribe function', typeof off4 === 'function');
off4();

/* ================================================================== */
G('5. Parameter controls, validation & clamping');
Sprout.setSpeakingIntensity(0.8);
ok('setSpeakingIntensity(0.8)', Math.abs(Sprout.getState().speakingIntensity - 0.8) < 1e-6);
Sprout.setIntensity(0.8);
ok('setIntensity(0.8)', Math.abs(Sprout.getState().emotionIntensity - 0.8) < 1e-6);
Sprout.setAnimationSpeed(1.0);
ok('setAnimationSpeed(1.0)', Math.abs(Sprout.getState().animationSpeed - 1.0) < 1e-6);
Sprout.setSpeakingSpeed(1.5);
ok('setSpeakingSpeed(1.5)', Math.abs(Sprout.getState().speakingSpeed - 1.5) < 1e-6);
Sprout.setMouthOpenness(0.7);
ok('setMouthOpenness(0.7)', Math.abs(Sprout.getState().mouthOpenness - 0.7) < 1e-6);
Sprout.setTransitionSpeed(1.2);
ok('setTransitionSpeed(1.2)', Math.abs(Sprout.getState().transitionSpeed - 1.2) < 1e-6);

Sprout.setIntensity(99);
ok('setIntensity clamps to max 1.5', Sprout.getState().emotionIntensity === 1.5);
Sprout.setAnimationSpeed(-5);
ok('setAnimationSpeed clamps to min 0.1', Sprout.getState().animationSpeed === 0.1);
Sprout.setSpeakingIntensity('nonsense');
ok('non-numeric input is ignored', Sprout.getState().speakingIntensity === 0.8);
Sprout.setParameters({ bodyBounce: 5 });
ok('setParameters clamps to spec max', Sprout.getState().bodyBounce === 1.5);
Sprout.setParameters({ bodyBounce: -1 });
ok('setParameters clamps to spec min', Sprout.getState().bodyBounce === 0);
Sprout.setParameters({ notARealParameter: 1 });
ok('unknown parameter is ignored', Sprout.getState().notARealParameter === undefined);
Sprout.setIntensity(1); Sprout.setAnimationSpeed(1); Sprout.setMouthOpenness(0);
Sprout.setTransitionSpeed(1); Sprout.setSpeakingSpeed(1); Sprout.setParameters({ bodyBounce: 0.22 });

/* ================================================================== */
G('6. Gaze, actions and idle control');
Sprout.lookAt('left');
ok('lookAt("left")', Sprout.getState().eyeX < 0, 'eyeX=' + Sprout.getState().eyeX);
Sprout.lookAt('right');
ok('lookAt("right")', Sprout.getState().eyeX > 0, 'eyeX=' + Sprout.getState().eyeX);
Sprout.lookAt('center');
ok('lookAt("center")', Sprout.getState().eyeX === 0 && Sprout.getState().eyeY === 0);
Sprout.lookAt({ x: 0.4, y: -0.2 });
ok('lookAt({x,y})', Math.abs(Sprout.getState().eyeX - 0.4) < 1e-6 &&
  Math.abs(Sprout.getState().eyeY + 0.2) < 1e-6);
Sprout.lookAt('center');

ok('blink() is exposed', typeof Sprout.blink === 'function');
Sprout.blink();
ok('blink() actually starts a blink', Sprout.getState().isBlinking === true);
frames(30, 16);
ok('blink completes on its own', Sprout.getState().isBlinking === false);

const tBefore = attr('character-inner', 'transform');
Sprout.bounce(1.0);
frames(2, 16);
ok('bounce() moves the rig', tBefore !== attr('character-inner', 'transform'));
const tBefore2 = attr('character-inner', 'transform');
Sprout.wobble(1.0);
frames(2, 16);
ok('wobble() moves the rig', tBefore2 !== attr('character-inner', 'transform'));

Sprout.setSpeaking(true);
ok('setSpeaking(true)', Sprout.getState().isSpeaking === true);
Sprout.setSpeaking(false);
ok('setSpeaking(false)', Sprout.getState().isSpeaking === false);

Sprout.setIdle(true);
ok('setIdle(true) → emotion idle', Sprout.getState().emotion === 'idle');
ok('setIdle(true) → autonomous life on', Sprout.getState().idleEnabled === true);
Sprout.setIdle(false);
ok('setIdle(false) freezes autonomous life', Sprout.getState().idleEnabled === false);
Sprout.setIdle(true);

/* ================================================================== */
G('6b. Still mode (freeze / resume the animation loop)');
const moveA = attr('character-inner', 'transform');
frames(2, 16);
ok('the loop is running before the freeze', moveA !== attr('character-inner', 'transform'));

Sprout.freezeAfter(5);
frames(20, 16);                                  // 5 frames of motion, then stop
const frozen = attr('character-inner', 'transform');
frames(20, 16);                                  // the loop is now dead
ok('freezeAfter() stops the animation loop', attr('character-inner', 'transform') === frozen);

Sprout.resumeAnimation();
const resumed = attr('character-inner', 'transform');
frames(2, 16);
ok('resumeAnimation() restarts the loop', resumed !== attr('character-inner', 'transform'));

/* ================================================================== */
G('7. Petting / blush chain');
Sprout.setEmotion('idle');
frames(3, 16);
const p1 = Sprout.poke();
ok('1st poke starts the chain', p1 && p1.chain === 1, JSON.stringify(p1));
frames(10, 16);                                   // 160 ms — still inside the window
const p2 = Sprout.poke();
ok('2nd poke deepens the chain', p2 && p2.chain === 2, JSON.stringify(p2));
frames(10, 16);
const p3 = Sprout.poke();
ok('3rd poke maxes the chain', p3 && p3.chain === 3, JSON.stringify(p3));
const p4 = Sprout.poke();
ok('4th poke stays capped at 3', p4 && p4.chain === 3, JSON.stringify(p4));
ok('blush target deepens with the chain', p1.blush < p2.blush && p2.blush < p3.blush,
  JSON.stringify([p1.blush, p2.blush, p3.blush]));
ok('petting changes the expression', Sprout.getState().emotion !== 'idle',
  'emotion=' + Sprout.getState().emotion);

/* the flush must actually reach the artwork */
frames(40, 16);
const blushOpacity = num('body-blush-tint', 'opacity');
ok('body flush tint reacts to petting', blushOpacity > 0.05, 'opacity=' + blushOpacity);
const cheek = rgbOf('cheek-left');
ok('cheeks shift toward red while petted', !!cheek && cheek.g < 140 && cheek.r > 220,
  'rgb=' + JSON.stringify(cheek));
ok('both cheeks match', JSON.stringify(rgbOf('cheek-left')) === JSON.stringify(rgbOf('cheek-right')));

/* going quiet returns it to idle and fades the flush */
frames(200, 16);                                  // 3.2 s > the 2.6 s chain window
ok('quiet period returns Sprout to idle', Sprout.getState().emotion === 'idle',
  'emotion=' + Sprout.getState().emotion);
ok('flush fades away when quiet', num('body-blush-tint', 'opacity') < 0.02,
  'opacity=' + num('body-blush-tint', 'opacity'));
const p5 = Sprout.poke();
ok('a new chain starts after the window expired', p5 && p5.chain === 1, JSON.stringify(p5));
frames(20, 16);

/* ================================================================== */
G('8. Rendering path (the SVG really updates)');
Sprout.setEmotion('laughing');
frames(4, 16);
ok('eye mode switches (open group hidden)', attr('eye-left-open', 'opacity') === '0');
ok('eye mode switches (closed group shown)', attr('eye-left-closed', 'opacity') === '1');
Sprout.setEmotion('angry');
frames(4, 16);
ok('anger effect layer activated', attr('fx-anger', 'opacity') === '1');
ok('tears hidden for angry', attr('fx-tears', 'opacity') === '0');
Sprout.setEmotion('crying');
frames(4, 16);
ok('tears activated for crying', attr('fx-tears', 'opacity') === '1');
const mouthD = attr('mouth-line', 'd');
ok('mouth geometry is set', !!mouthD && mouthD.indexOf('M') === 0, String(mouthD));
ok('mouth ghost layer exists for crossfades', !!el('mouth-line-ghost'));
ok('brow ghost layer exists for crossfades', !!el('eyebrows-ghost'));

/* crossfade: the outgoing shape is handed to the ghost layer */
Sprout.setEmotion('happy');
const happyMouth = attr('mouth-line', 'd');
const happyBrow = attr('eyebrow-left', 'd');
Sprout.setEmotion('sad');
const sadMouth = attr('mouth-line', 'd');
ok('mouth geometry follows the emotion', happyMouth !== sadMouth);
ok('ghost holds the outgoing mouth shape', attr('mouth-line-ghost', 'd') === happyMouth,
  'ghost=' + attr('mouth-line-ghost', 'd'));
ok('brow geometry follows the emotion', attr('eyebrow-left', 'd') !== happyBrow);
ok('brow ghost holds the outgoing shape', attr('eyebrow-left-ghost', 'd') === happyBrow,
  'ghost=' + attr('eyebrow-left-ghost', 'd'));

/* the rig transform is written every frame and eases rather than snapping */
Sprout.setEmotion('sleeping');
frames(2, 16);
const eyeA = attr('eye-left-group', 'transform');
frames(2, 16);
const eyeB = attr('eye-left-group', 'transform');
ok('eye scale eases toward the target (no snapping)', eyeA !== eyeB, eyeA + ' vs ' + eyeB);
ok('rig transform is written', /translate/.test(attr('character-inner', 'transform') || ''));
ok('ground shadow reacts', /scale/.test(attr('ground-shadow', 'transform') || ''));
ok('leaves animate independently', /rotate/.test(attr('leaf-left', 'transform') || ''));

/* mouth openness is independent of the rest of the character */
Sprout.setEmotion('idle');
Sprout.setMouthOpenness(0.8);
frames(10, 16);
ok('open mouth shows the cavity', attr('mouth-open-group', 'opacity') === '1');
ok('closed mouth line hides while open', attr('mouth-line', 'opacity') === '0');
ok('open mouth does not disturb the body', /translate/.test(attr('character-inner', 'transform') || ''));
Sprout.setMouthOpenness(0);
frames(24, 16);
ok('mouth closes again', attr('mouth-open-group', 'opacity') === '0',
  'open-group opacity=' + attr('mouth-open-group', 'opacity'));

/* ================================================================== */
G('9. Backend (Python FastAPI WebSocket) message handling');
Sprout.handleServerMessage({ type: 'emotion', emotion: 'sad', intensity: 0.8 });
ok('{"type":"emotion"}', Sprout.getState().emotion === 'sad' &&
  Math.abs(Sprout.getState().emotionIntensity - 0.8) < 1e-6);

Sprout.handleServerMessage({ type: 'speech_start', emotion: 'happy', speakingIntensity: 0.9, speakingSpeed: 1.2 });
ok('{"type":"speech_start"}', Sprout.getState().isSpeaking === true &&
  Sprout.getState().emotion === 'happy',
  'speaking=' + Sprout.getState().isSpeaking + ' emotion=' + Sprout.getState().emotion);
Sprout.handleServerMessage({ type: 'speech_end' });
ok('{"type":"speech_end"}', Sprout.getState().isSpeaking === false);

Sprout.handleServerMessage({ type: 'look', direction: 'left' });
ok('{"type":"look","direction"}', Sprout.getState().eyeX < 0);
Sprout.handleServerMessage({ type: 'look', x: -0.6, y: 0.25 });
ok('{"type":"look",x,y}', Math.abs(Sprout.getState().eyeX + 0.6) < 1e-6 &&
  Math.abs(Sprout.getState().eyeY - 0.25) < 1e-6);

Sprout.handleServerMessage({ type: 'parameters', parameters: { bodyBounce: 1.1, leafSway: 0.8 } });
ok('{"type":"parameters"}', Math.abs(Sprout.getState().bodyBounce - 1.1) < 1e-6 &&
  Math.abs(Sprout.getState().leafSway - 0.8) < 1e-6);

Sprout.handleServerMessage({ type: 'action', action: 'blink' });
ok('{"type":"action","blink"} starts a blink', Sprout.getState().isBlinking === true);
Sprout.handleServerMessage({ type: 'action', action: 'bounce', strength: 1.0 });
Sprout.handleServerMessage({ type: 'action', action: 'wobble', strength: 0.8 });
ok('{"type":"action","bounce"/"wobble"} accepted', true);
Sprout.handleServerMessage({ type: 'action', action: 'reset' });
ok('{"type":"action","action":"reset"}', Sprout.getState().emotion === 'idle');

let threw = false;
try { Sprout.handleServerMessage({ type: 'totally_unknown' }); } catch (e) { threw = true; }
ok('unknown message type does not throw', !threw);
threw = false;
try { Sprout.handleServerMessage(null); } catch (e) { threw = true; }
ok('null message does not throw', !threw);
threw = false;
try { Sprout.handleServerMessage({ type: 'emotion', emotion: 'not-real' }); } catch (e) { threw = true; }
ok('unknown emotion in a message does not throw', !threw);
threw = false;
try { Sprout.handleServerMessage('a string'); } catch (e) { threw = true; }
ok('non-object message does not throw', !threw);

/* ================================================================== */
G('10. WebSocket bridge lifecycle');
Sprout.connectServer('ws://127.0.0.1:8765/ws/sprout');
ok('connectServer opens a socket', sockets.length === 1, 'sockets=' + sockets.length);
ok('bridge uses the supplied URL', sockets[0].url === 'ws://127.0.0.1:8765/ws/sprout');
sockets[0].onopen();
ok('client_ready handshake is sent on open', sockets[0].sent.length === 1 &&
  JSON.parse(sockets[0].sent[0]).type === 'client_ready',
  sockets[0].sent.join('|'));
const handshake = JSON.parse(sockets[0].sent[0]);
ok('handshake carries the current state', !!handshake.state);
ok('handshake carries the parameter schema', !!handshake.parameterSpecs &&
  Object.keys(handshake.parameterSpecs).length > 10);
ok('handshake carries the emotion catalogue', Array.isArray(handshake.emotions) &&
  handshake.emotions.length === 25, 'got ' + (handshake.emotions || []).length);
Sprout.disconnectServer();
ok('disconnectServer closes the socket', sockets[0].readyState === 3);

/* a message arriving over the wire drives the character */
Sprout.connectServer('ws://127.0.0.1:8765/ws/sprout');
sockets[1].onmessage({ data: JSON.stringify({ type: 'emotion', emotion: 'excited' }) });
ok('incoming socket message drives the character', Sprout.getState().emotion === 'excited');
sockets[1].onmessage({ data: '{not json' });
ok('malformed JSON on the wire does not throw', true);
Sprout.disconnectServer();

/* ================================================================== */
G('11. Presets & reset');
Sprout.setParameters({ bodyBounce: 1.4, leafSway: 1.2 });
Sprout.savePreset();
Sprout.setParameters({ bodyBounce: 0.1 });
Sprout.restorePreset();
ok('save/restore preset round-trips', Math.abs(Sprout.getState().bodyBounce - 1.4) < 1e-6);
Sprout.resetParameters();
ok('resetParameters restores defaults', Sprout.getState().bodyBounce === 0.22 &&
  Sprout.getState().emotion === 'idle');

/* ================================================================== */
G('12. Deep links (index.html?emotion=…&panel=1)');
const deep = makeSandbox({ search: '?emotion=angry&panel=1' });
ok('?emotion=angry opens in that emotion', deep.sandbox.Sprout.getState().emotion === 'angry',
  'emotion=' + deep.sandbox.Sprout.getState().emotion);
const deepBad = makeSandbox({ search: '?emotion=not-a-real-emotion' });
ok('?emotion=<unknown> falls back to idle', deepBad.sandbox.Sprout.getState().emotion === 'idle',
  'emotion=' + deepBad.sandbox.Sprout.getState().emotion);

/* ================================================================== */
G('13. Preset shapes match what the engine actually implements');
const engineSrc = fs.readFileSync(path.join(__dirname, 'animations.js'), 'utf8');

/** Extract the key names of a `const x = { ... };` table from the engine source. */
function tableKeys(tableName) {
  const m = engineSrc.match(new RegExp('const\\s+' + tableName + '\\s*=\\s*\\{([\\s\\S]*?)\\n\\s*\\};'));
  if (!m) return null;
  const keys = new Set();
  m[1].split('\n').forEach((line) => {
    const km = line.match(/^\s*([A-Za-z0-9_]+)\s*:/);
    if (km) keys.add(km[1]);
  });
  return keys;
}

const browKeys = tableKeys('browPaths');
const mouthKeys = tableKeys('mouthPaths');
const fxKeys = new Set(Array.from(engineSrc.matchAll(/activeFx\.has\('([a-z]+)'\)/g)).map((m) => m[1]));
const eyeModes = new Set(['open', 'closedHappy', 'closedSleep', 'closedSqueeze', 'winkRight', 'hearts']);

ok('the engine exposes a browPaths table', !!browKeys && browKeys.size > 0);
ok('the engine exposes a mouthPaths table', !!mouthKeys && mouthKeys.size > 0);

const badBrow = names.filter((n) => !browKeys.has(SproutEmotions.EMOTIONS[n].browMode));
ok('every emotion uses a real brow shape', badBrow.length === 0,
  badBrow.map((n) => n + ':' + SproutEmotions.EMOTIONS[n].browMode).join(', '));

const badMouth = names.filter((n) => !mouthKeys.has(SproutEmotions.EMOTIONS[n].mouthType));
ok('every emotion uses a real mouth shape', badMouth.length === 0,
  badMouth.map((n) => n + ':' + SproutEmotions.EMOTIONS[n].mouthType).join(', '));

const badFx = [];
names.forEach((n) => (SproutEmotions.EMOTIONS[n].fx || []).forEach((f) => {
  if (!fxKeys.has(f)) badFx.push(n + ':' + f);
}));
ok('every emotion uses real particle effects', badFx.length === 0, badFx.join(', '));

const badEye = names.filter((n) => !eyeModes.has(SproutEmotions.EMOTIONS[n].eyeMode));
ok('every emotion uses a real eye mode', badEye.length === 0,
  badEye.map((n) => n + ':' + SproutEmotions.EMOTIONS[n].eyeMode).join(', '));

/* ================================================================== */
console.log('\n' + (fail === 0
  ? '\x1b[32m\x1b[1mALL CHECKS PASSED\x1b[0m  ' + pass + ' passed'
  : '\x1b[31m\x1b[1m' + fail + ' CHECK(S) FAILED\x1b[0m  ' + pass + ' passed, ' + fail + ' failed'));
process.exit(fail === 0 ? 0 : 1);

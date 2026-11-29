/**
 * SPROUT — Parameter-Driven 60fps SVG Animation & Speech Engine
 * Smooth spring/lerp interpolation, independent facial/body rigs, and Web Audio API lip-sync.
 */
(function (global) {
  'use strict';

  const { PARAMETER_SPECS, EMOTIONS, resolveEmotionKey } = global.SproutEmotions;

  function clamp(val, min, max) {
    return Math.max(min, Math.min(max, val));
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  /* Small colour helpers used for the petting blush ramp. */
  function hexToRgb(hex) {
    const h = hex.replace('#', '');
    return {
      r: parseInt(h.substring(0, 2), 16),
      g: parseInt(h.substring(2, 4), 16),
      b: parseInt(h.substring(4, 6), 16)
    };
  }

  function mixHex(from, to, t) {
    const a = hexToRgb(from);
    const b = hexToRgb(to);
    const r = Math.round(a.r + (b.r - a.r) * t);
    const g = Math.round(a.g + (b.g - a.g) * t);
    const bl = Math.round(a.b + (b.b - a.b) * t);
    return `rgb(${r},${g},${bl})`;
  }

  /* Petting (blush chain) tuning. */
  const CHEEK_BASE_COLOR = '#F9A396';   /* resting coral blush          */
  const CHEEK_RED_COLOR  = '#EE4B6A';   /* deep flush after lots of love */
  const POKE_CHAIN_WINDOW = 2.6;       /* seconds between taps to chain */
  const POKE_MAX_CHAIN    = 3;          /* tap, tap, tap → deepest blush */

  class SproutEngine {
    constructor() {
      this.listeners = {
        emotionChanged: [],
        speakingStarted: [],
        speakingEnded: [],
        parametersChanged: []
      };

      // User-configurable control parameters (validated against PARAMETER_SPECS)
      this.params = {};
      Object.keys(PARAMETER_SPECS).forEach((k) => {
        this.params[k] = PARAMETER_SPECS[k].default;
      });

      // Saved user preset snapshot
      this.savedPreset = { ...this.params };

      // Internal continuous interpolation state (allows glitch-free rapid emotion switching)
      this.currentVisual = {
        eyeScale: 1.0,
        eyeSquashY: 1.0,
        topLid: 0,
        bottomLid: 0,
        eyeX: 0,
        eyeY: 0,
        cheekIntensity: 0.9,
        mouthOpenness: 0,
        mouthWidth: 1.0,
        bodyDroop: 0,
        bodyRotation: 0,
        leafDroop: 0,
        tintOpacity: 0
      };

      // Runtime animation clocks & impulse states
      this.time = 0;
      this.lastFrameTime = performance.now();
      this.reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

      // Blinking state
      this.blinkTimer = 2.2;
      this.blinkProgress = 0; // 0 = open, 1 = fully closed
      this.isBlinking = false;

      // Autonomous idle micro-behavior state
      this.idleGazeTimer = 3.0;
      this.targetAutoGazeX = 0;
      this.targetAutoGazeY = 0;
      this.manualGazeOverride = false;
      this.manualGazeTimer = 0;
      // When false, Sprout stops blinking and drifting on its own (it still
      // renders whatever emotion is active — only the autonomous life stops).
      this.idleEnabled = true;

      // Petting / blush chain: tapping Sprout blushes it, tapping again within
      // POKE_CHAIN_WINDOW seconds deepens the flush, and going quiet returns
      // it to idle.
      this.blushBoost = 0;          /* 0 → 1, current flush strength      */
      this.blushTarget = 0;         /* where the flush is heading          */
      this.pokeChain = 0;           /* consecutive taps in the chain       */
      this.lastPokeTime = -99;
      this.pokeIdleTimer = 0;       /* countdown back to idle              */
      this.pokeEmotion = null;      /* emotion we own, so we can restore it */

      // One-shot physics impulses (bounce, wobble, squish)
      this.impulseBounce = 0;
      this.impulseBounceVel = 0;
      this.impulseWobble = 0;
      this.impulseWobblePhase = 0;

      // Speaking & Audio Sync state
      this.isSpeaking = false;
      this.speechTimer = 0;
      this.speechDuration = 0; // 0 = indefinite until stopSpeaking()
      this.speechPhase = 0;
      this.speechSyllableTarget = 0;
      this.audioAnalyser = null;
      this.audioDataArray = null;
      this.audioContext = null;

      // DOM element cache
      this.dom = {};

      // Still mode: freeze the animation loop after N frames so the character
      // settles into a deterministic pose (contact sheets, screenshot tooling,
      // automated visual regression). See freezeAfter() / resumeAnimation().
      this.stillMode = false;
      this.stillFramesLeft = 0;
      this.loopRunning = false;

      this._cacheDOM();
      this._applyEmotionStructure('idle');
      this._startLoop();
    }

    _cacheDOM() {
      const ids = [
        'sprout-svg', 'ground-shadow', 'character-inner',
        'body-group', 'body-emotion-tint', 'body-blush-tint',
        'crown-group', 'soil-patch', 'sprout-plant', 'leaf-left', 'leaf-right',
        'face-group', 'cheeks-group', 'cheek-left', 'cheek-right',
        'eye-left-group', 'eye-left-open', 'eye-left-base', 'eye-left-highlights', 'eye-left-hl-sub', 'eyelid-left-top', 'eyelid-left-bottom',
        'eye-left-closed', 'eye-left-arc-happy', 'eye-left-arc-sleep', 'eye-left-arc-squeeze', 'eye-left-heart',
        'eye-right-group', 'eye-right-open', 'eye-right-base', 'eye-right-highlights', 'eye-right-hl-sub', 'eyelid-right-top', 'eyelid-right-bottom',
        'eye-right-closed', 'eye-right-arc-happy', 'eye-right-arc-sleep', 'eye-right-arc-squeeze', 'eye-right-heart',
        'eyebrows-group', 'eyebrows-ghost', 'eyebrow-left', 'eyebrow-right',
        'mouth-group', 'mouth-line', 'mouth-line-ghost', 'mouth-open-group', 'mouth-cavity', 'mouth-tongue', 'mouth-blep',
        'fx-tears', 'tear-drop-l1', 'tear-drop-l2', 'tear-drop-r1', 'tear-drop-r2',
        'fx-sweat', 'fx-zzz', 'zzz-1', 'zzz-2', 'zzz-3',
        'fx-hearts', 'float-heart-1', 'float-heart-2',
        'fx-sparkles', 'sparkle-1', 'sparkle-2',
        'fx-question', 'fx-anger'
      ];
      ids.forEach((id) => {
        this.dom[id] = document.getElementById(id);
      });
    }

    /* ======================================================================
       PETTING — tap / tap / tap
       A tap makes Sprout react and blush. Tapping again within
       POKE_CHAIN_WINDOW seconds deepens the flush (pink → red). Going quiet
       for longer than the window returns it to idle and the blush fades.
       ====================================================================== */
    poke() {
      const now = this.time;
      const chained = (now - this.lastPokeTime) <= POKE_CHAIN_WINDOW;
      this.lastPokeTime = now;

      this.pokeChain = chained ? Math.min(this.pokeChain + 1, POKE_MAX_CHAIN) : 1;
      this.blushTarget = this.pokeChain / POKE_MAX_CHAIN;
      this.pokeIdleTimer = POKE_CHAIN_WINDOW;

      /* Physical reaction */
      this.bounce(0.55 + this.pokeChain * 0.18);
      this.blink();

      /* Only take over the expression when Sprout is in a neutral or already
         petting state — never stomp on a mood the AI set on purpose. */
      const petReactions = ['happy', 'excited', 'playful', 'love', 'surprised'];
      const current = this.params.emotion;
      if (current === 'idle' || petReactions.indexOf(current) >= 0) {
        const cycle = ['happy', 'excited', 'playful', 'love', 'surprised'];
        const pick = cycle[(this.pokeChain - 1) % cycle.length];
        this.setEmotion(pick);
        this.pokeEmotion = pick;
      }

      this._emit('parametersChanged', this.getState());
      return { chain: this.pokeChain, blush: this.blushTarget };
    }

    /* ======================================================================
       EVENT SYSTEM
       ====================================================================== */
    on(eventName, callback) {
      if (this.listeners[eventName] && typeof callback === 'function') {
        this.listeners[eventName].push(callback);
      }
      return () => this.off(eventName, callback);
    }

    off(eventName, callback) {
      if (!this.listeners[eventName]) return;
      this.listeners[eventName] = this.listeners[eventName].filter((cb) => cb !== callback);
    }

    _emit(eventName, payload) {
      if (!this.listeners[eventName]) return;
      this.listeners[eventName].forEach((cb) => {
        try {
          cb(payload);
        } catch (err) {
          console.error('[Sprout Event Error]', err);
        }
      });
    }

    /* ======================================================================
       PARAMETER VALIDATION & UPDATES
       ====================================================================== */
    setParameters(paramObj = {}, silent = false) {
      if (!paramObj || typeof paramObj !== 'object') return this.getState();

      if (typeof paramObj.emotion === 'string') {
        const resolved = resolveEmotionKey(paramObj.emotion);
        if (resolved && resolved !== this.params.emotion) {
          this.setEmotion(resolved, {
            intensity: paramObj.emotionIntensity !== undefined ? paramObj.emotionIntensity : this.params.emotionIntensity,
            preserveCustomParams: true
          });
        }
      }

      Object.keys(paramObj).forEach((key) => {
        if (key === 'emotion') return;
        const spec = PARAMETER_SPECS[key];
        if (!spec || spec.type !== 'number') return;
        const num = Number(paramObj[key]);
        if (!Number.isFinite(num)) return;
        this.params[key] = clamp(num, spec.min, spec.max);

        // If user manually updates gaze sliders, hold manual gaze briefly
        if (key === 'eyeX' || key === 'eyeY') {
          this.manualGazeOverride = true;
          this.manualGazeTimer = 4.0;
        }
      });

      if (!silent) {
        this._emit('parametersChanged', this.getState());
      }
      return this.getState();
    }

    resetParameters() {
      const defaults = {};
      Object.keys(PARAMETER_SPECS).forEach((k) => {
        defaults[k] = PARAMETER_SPECS[k].default;
      });
      this.manualGazeOverride = false;
      this.stopSpeaking();
      this.setEmotion('idle', { intensity: 1.0 });
      this.setParameters(defaults);
      return this.getState();
    }

    savePreset() {
      this.savedPreset = { ...this.params };
      return { ...this.savedPreset };
    }

    restorePreset() {
      const targetEmotion = this.savedPreset.emotion || 'idle';
      this.setEmotion(targetEmotion, { intensity: this.savedPreset.emotionIntensity });
      this.setParameters(this.savedPreset);
      return this.getState();
    }

    getState() {
      return {
        ...this.params,
        isSpeaking: this.isSpeaking,
        isBlinking: this.isBlinking,
        idleEnabled: this.idleEnabled
      };
    }

    /* ======================================================================
       CROSSFADES
       SVG path data cannot be interpolated by CSS, so every discrete shape
       swap (mouth curve, eyebrow shape) is dissolved by handing the outgoing
       geometry to a "ghost" layer and fading it out while the new shape fades
       in. Everything else (eye modes, particle effects, sparkles) crossfades
       purely through CSS opacity transitions.
       ====================================================================== */
    _crossfadeMouth(newD) {
      const line = this.dom['mouth-line'];
      const ghost = this.dom['mouth-line-ghost'];
      if (!line) return;
      if (!ghost) { line.setAttribute('d', newD); return; }

      const oldD = line.getAttribute('d');
      /* Nothing to dissolve yet (fresh element / no baked-in path): write directly. */
      if (!oldD) { line.setAttribute('d', newD); return; }
      if (oldD === newD) return;

      ghost.setAttribute('d', oldD);
      ghost.setAttribute('opacity', '1');
      line.setAttribute('d', newD);

      /* one frame later the ghost starts fading out (CSS transition does the rest) */
      if (this._ghostRaf) cancelAnimationFrame(this._ghostRaf);
      this._ghostRaf = requestAnimationFrame(() => {
        ghost.setAttribute('opacity', '0');
      });
    }

    _crossfadeBrows(bp) {
      const group = this.dom['eyebrows-group'];
      const ghost = this.dom['eyebrows-ghost'];
      if (!group || !ghost) return;

      const liveL = this.dom['eyebrow-left'];
      const liveR = this.dom['eyebrow-right'];
      const ghostL = document.getElementById('eyebrow-left-ghost');
      const ghostR = document.getElementById('eyebrow-right-ghost');
      if (!liveL || !liveR || !ghostL || !ghostR) return;

      const oldL = liveL.getAttribute('d');
      const oldR = liveR.getAttribute('d');
      const oldOp = group.getAttribute('opacity');
      if (oldL === bp.l && oldR === bp.r) {
        group.setAttribute('opacity', bp.op);
        return;
      }

      /* Only hand the ghost real geometry — never a null/empty path. */
      if (oldL) ghostL.setAttribute('d', oldL);
      if (oldR) ghostR.setAttribute('d', oldR);
      ghost.setAttribute('opacity', oldOp || '0');

      liveL.setAttribute('d', bp.l);
      liveR.setAttribute('d', bp.r);
      group.setAttribute('opacity', bp.op);

      if (this._browRaf) cancelAnimationFrame(this._browRaf);
      this._browRaf = requestAnimationFrame(() => {
        ghost.setAttribute('opacity', '0');
      });
    }

    /* ======================================================================
       EMOTION & EXPRESSION CONTROL
       ====================================================================== */
    setEmotion(emotionName, options = {}) {
      const resolved = resolveEmotionKey(emotionName);
      if (!resolved) {
        console.warn(`[Sprout] Unknown emotion "${emotionName}". Falling back to "idle".`);
        return this.setEmotion('idle', options);
      }

      const prevEmotion = this.params.emotion;
      const preset = EMOTIONS[resolved];
      let intensity = this.params.emotionIntensity;
      if (typeof options === 'number') {
        intensity = clamp(options, PARAMETER_SPECS.emotionIntensity.min, PARAMETER_SPECS.emotionIntensity.max);
        options = { intensity };
      } else if (options && options.intensity !== undefined) {
        intensity = clamp(Number(options.intensity), PARAMETER_SPECS.emotionIntensity.min, PARAMETER_SPECS.emotionIntensity.max);
      }

      this.params.emotion = resolved;
      this.params.emotionIntensity = intensity;

      // Apply preset driving parameters unless caller explicitly wants to preserve overrides
      if (!options.preserveCustomParams) {
        this.params.eyeScale = preset.eyeScale;
        this.params.mouthOpenness = preset.mouthOpenness;
        this.params.mouthWidth = preset.mouthWidth;
        this.params.bodyBounce = preset.bodyBounce;
        this.params.bodySquish = preset.bodySquish;
        this.params.bodyWobble = preset.bodyWobble;
        this.params.bodyRotation = preset.bodyRotation;
        this.params.leafSway = preset.leafSway;
        this.params.cheekIntensity = preset.cheekIntensity;
        this.params.blinkSpeed = preset.blinkSpeed !== undefined ? preset.blinkSpeed : 1.0;
        this.params.blinkDuration = preset.blinkDuration !== undefined ? preset.blinkDuration : 0.15;

        if (preset.defaultGaze) {
          this.params.eyeX = preset.defaultGaze.x;
          this.params.eyeY = preset.defaultGaze.y;
          this.manualGazeOverride = true;
          this.manualGazeTimer = 3.5;
        } else {
          this.params.eyeX = 0;
          this.params.eyeY = 0;
          this.manualGazeOverride = false;
        }
      }

      // Apply discrete SVG paths (eyebrows, closed eyes, mouth shapes, particle FX)
      this._applyEmotionStructure(resolved);

      // Handle robot "speaking" emotion auto-speech toggle
      if (preset.autoSpeak && !this.isSpeaking) {
        this.speak();
      } else if (!preset.autoSpeak && prevEmotion === 'speaking' && this.isSpeaking && !options.keepSpeaking) {
        this.stopSpeaking();
      }

      // Subtle transition pop impulse on expressive emotions
      if (resolved !== 'idle' && resolved !== 'sleeping' && resolved !== 'lonely') {
        this.impulseBounceVel = Math.max(this.impulseBounceVel, 2.2 * Math.min(intensity, 1.2));
      }

      if (prevEmotion !== resolved) {
        this._emit('emotionChanged', {
          emotion: resolved,
          previousEmotion: prevEmotion,
          intensity
        });
      }
      this._emit('parametersChanged', this.getState());
      return this.getState();
    }

    _applyEmotionStructure(emotionKey) {
      const preset = EMOTIONS[emotionKey] || EMOTIONS.idle;
      const d = this.dom;
      if (!d['sprout-svg']) return;

      // 1. Eye Mode (open, closedHappy, closedSleep, closedSqueeze, winkRight, hearts)
      const setEyeVisualMode = (side, mode) => {
        const openG = d[`eye-${side}-open`];
        const closedG = d[`eye-${side}-closed`];
        const heartG = d[`eye-${side}-heart`];
        const arcHappy = d[`eye-${side}-arc-happy`];
        const arcSleep = d[`eye-${side}-arc-sleep`];
        const arcSqueeze = d[`eye-${side}-arc-squeeze`];

        openG.setAttribute('opacity', mode === 'open' ? '1' : '0');
        closedG.setAttribute('opacity', (mode === 'closedHappy' || mode === 'closedSleep' || mode === 'closedSqueeze') ? '1' : '0');
        heartG.setAttribute('opacity', mode === 'hearts' ? '1' : '0');

        arcHappy.setAttribute('opacity', mode === 'closedHappy' ? '1' : '0');
        arcSleep.setAttribute('opacity', mode === 'closedSleep' ? '1' : '0');
        arcSqueeze.setAttribute('opacity', mode === 'closedSqueeze' ? '1' : '0');
      };

      if (preset.eyeMode === 'winkRight') {
        setEyeVisualMode('left', 'open');
        setEyeVisualMode('right', 'closedHappy');
      } else {
        setEyeVisualMode('left', preset.eyeMode);
        setEyeVisualMode('right', preset.eyeMode);
      }

      // Eye Sparkles
      const sparkleOp = preset.sparkle ? '0.95' : '0';
      d['eye-left-hl-sub'].setAttribute('opacity', sparkleOp);
      d['eye-right-hl-sub'].setAttribute('opacity', sparkleOp);

      // 2. Eyebrows Geometry
      const browG = d['eyebrows-group'];
      const browL = d['eyebrow-left'];
      const browR = d['eyebrow-right'];

      const browPaths = {
        hidden:     { op: '0', l: 'M 234 233 Q 250 227 266 233', r: 'M 334 233 Q 350 227 366 233' },
        happy:      { op: '0.75', l: 'M 235 230 Q 250 222 265 230', r: 'M 335 230 Q 350 222 365 230' },
        raised:     { op: '0.9', l: 'M 233 224 Q 250 214 267 224', r: 'M 333 224 Q 350 214 367 224' },
        raisedHigh: { op: '0.95', l: 'M 232 219 Q 250 207 268 219', r: 'M 332 219 Q 350 207 368 219' },
        sad:        { op: '0.95', l: 'M 233 236 Q 248 231 266 224', r: 'M 334 224 Q 352 231 367 236' },
        angry:      { op: '1', l: 'M 233 225 L 268 238', r: 'M 367 225 L 332 238' },
        worried:    { op: '0.95', l: 'M 232 233 Q 250 224 267 221', r: 'M 333 221 Q 350 224 368 233' },
        confused:   { op: '1', l: 'M 233 234 Q 250 232 267 235', r: 'M 333 224 Q 350 214 367 223' },
        sleepy:     { op: '0.75', l: 'M 234 235 Q 250 232 266 235', r: 'M 334 235 Q 350 232 366 235' },
        smug:       { op: '1', l: 'M 234 235 L 266 233', r: 'M 333 225 Q 350 216 367 226' },
        disgusted:  { op: '1', l: 'M 233 231 Q 250 236 267 234', r: 'M 333 228 L 367 234' },
        playful:    { op: '0.9', l: 'M 233 225 Q 250 216 267 225', r: 'M 334 232 Q 350 227 366 232' },
        thinking:   { op: '0.95', l: 'M 234 235 Q 250 233 266 235', r: 'M 333 221 Q 350 212 367 222' },
        attentive:  { op: '0.8', l: 'M 234 227 Q 250 220 266 227', r: 'M 334 227 Q 350 220 366 227' },
        judging:    { op: '1', l: 'M 233 234 L 267 234', r: 'M 333 231 Q 350 224 367 230' }
      };

      const bp = browPaths[preset.browMode] || browPaths.hidden;
      this._crossfadeBrows(bp);

      // 3. Closed Mouth Line Geometry
      const mouthBlep = d['mouth-blep'];
      mouthBlep.setAttribute('opacity', preset.mouthType === 'blep' ? '1' : '0');

      const mouthPaths = {
        smile:        'M -16 -3 C -9 10, 9 10, 16 -3',
        bigSmile:     'M -20 -4 C -11 13, 11 13, 20 -4',
        smallSmile:   'M -12 -2 C -6 7, 6 7, 12 -2',
        catSmile:     'M -18 -2 C -11 9, -3 8, 0 1 C 3 8, 11 9, 18 -2',
        frown:        'M -14 7 C -6 -3, 6 -3, 14 7',
        smallFrown:   'M -10 6 C -4 -1, 4 -1, 10 6',
        angryFrown:   'M -16 8 C -6 -5, 6 -5, 16 8',
        crooked:      'M -14 3 Q -3 6 4 1 Q 10 -3 15 2',
        smirk:        'M -13 2 Q 2 8 17 -5',
        disgusted:    'M -15 6 Q -6 -3 1 4 Q 8 9 15 2',
        blep:         'M -15 -2 C -7 8, 7 8, 15 -2',
        hmm:          'M -9 3 Q 0 1 9 4',
        pleading:     'M -12 5 Q -5 -1 0 3 Q 5 -1 12 5',
        flat:         'M -14 2 L 14 2',
        wavySad:      'M -15 6 Q -7 0 0 5 Q 7 0 15 6',
        wavyScared:   'M -14 5 Q -7 0 0 5 Q 7 0 14 5',
        openJoy:      'M -16 -3 C -9 10, 9 10, 16 -3',
        openLaugh:    'M -18 -3 C -9 10, 9 10, 18 -3',
        openO:        'M -10 2 Q 0 5 10 2',
        yawn:         'M -10 2 Q 0 5 10 2',
        sleepO:       'M -8 2 Q 0 4 8 2',
        thirstyPant:  'M -15 6 Q -7 0 0 5 Q 7 0 15 6'
      };
      this._crossfadeMouth(mouthPaths[preset.mouthType] || mouthPaths.smile);
      // 4. Body Emotion Tint Color
      d['body-emotion-tint'].setAttribute('fill', preset.tintColor || '#FF8A80');

      // 5. Particle & Emotion Effect Layers
      const activeFx = new Set(preset.fx || []);
      d['fx-tears'].setAttribute('opacity', activeFx.has('tears') ? '1' : '0');
      d['fx-sweat'].setAttribute('opacity', activeFx.has('sweat') ? '1' : '0');
      d['fx-zzz'].setAttribute('opacity', activeFx.has('zzz') ? '1' : '0');
      d['fx-hearts'].setAttribute('opacity', activeFx.has('hearts') ? '1' : '0');
      d['fx-sparkles'].setAttribute('opacity', activeFx.has('sparkles') ? '1' : '0');
      d['fx-question'].setAttribute('opacity', activeFx.has('question') ? '1' : '0');
      d['fx-anger'].setAttribute('opacity', activeFx.has('anger') ? '1' : '0');
    }

    /* ======================================================================
       SPEAKING & WEB AUDIO API SYNCHRONIZATION
       ====================================================================== */
    speak(options = {}) {
      const wasSpeaking = this.isSpeaking;
      this.isSpeaking = true;
      this.speechTimer = 0;
      /* A non-numeric or negative duration must not become NaN — NaN would
         never satisfy "duration > 0" and the mouth would speak forever. */
      const duration = Number(options.duration);
      this.speechDuration = Number.isFinite(duration) && duration > 0 ? duration : 0;

      if (options.intensity !== undefined) {
        this.setSpeakingIntensity(options.intensity);
      }
      if (options.speed !== undefined) {
        this.setSpeakingSpeed(options.speed);
      }

      if (!wasSpeaking) {
        this._emit('speakingStarted', {
          speakingSpeed: this.params.speakingSpeed,
          speakingIntensity: this.params.speakingIntensity
        });
      }
      this._emit('parametersChanged', this.getState());
    }

    stopSpeaking() {
      if (!this.isSpeaking) return;
      this.isSpeaking = false;
      this.speechDuration = 0;
      const preset = EMOTIONS[this.params.emotion] || EMOTIONS.idle;
      this.params.mouthOpenness = preset.mouthOpenness;
      this._emit('speakingEnded', {});
      this._emit('parametersChanged', this.getState());
    }

    setSpeaking(active, options = {}) {
      if (active) {
        this.speak(options);
      } else {
        this.stopSpeaking();
      }
    }

    setSpeakingIntensity(value) {
      return this.setParameters({ speakingIntensity: value });
    }

    setSpeakingSpeed(value) {
      return this.setParameters({ speakingSpeed: value });
    }

    setMouthOpenness(value) {
      return this.setParameters({ mouthOpenness: value });
    }

    setTransitionSpeed(value) {
      return this.setParameters({ transitionSpeed: value });
    }

    /**
     * Optional: Attach a Web Audio API MediaElementAudioSourceNode, MediaStream, or AudioNode
     * so mouth movements react dynamically to real TTS audio amplitude without altering audio playback rate.
     */
    attachAudioSource(audioElementOrNode, existingContext = null) {
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        this.audioContext = existingContext || this.audioContext || new AudioCtx();
        if (this.audioContext.state === 'suspended') {
          this.audioContext.resume();
        }
        this.audioAnalyser = this.audioContext.createAnalyser();
        this.audioAnalyser.fftSize = 256;
        this.audioAnalyser.smoothingTimeConstant = 0.55;
        this.audioDataArray = new Uint8Array(this.audioAnalyser.frequencyBinCount);

        if (audioElementOrNode instanceof HTMLMediaElement) {
          const src = this.audioContext.createMediaElementSource(audioElementOrNode);
          src.connect(this.audioAnalyser);
          this.audioAnalyser.connect(this.audioContext.destination);
        } else if (audioElementOrNode && typeof audioElementOrNode.connect === 'function') {
          audioElementOrNode.connect(this.audioAnalyser);
        }
        return true;
      } catch (err) {
        console.warn('[Sprout] Could not attach Web Audio source:', err);
        return false;
      }
    }

    detachAudioSource() {
      this.audioAnalyser = null;
      this.audioDataArray = null;
    }

    /* ======================================================================
       IDLE BEHAVIOUR TOGGLE
       setIdleEnabled(false) freezes the autonomous life (random blinking and
       gaze drift) while keeping the current expression on screen.
       ====================================================================== */
    setIdleEnabled(enabled) {
      this.idleEnabled = !!enabled;
      if (this.idleEnabled) {
        // Restart the autonomous clocks from a natural, slightly random offset
        this.blinkTimer = 1.8 + Math.random() * 2.4;
        this.idleGazeTimer = 2.0 + Math.random() * 2.5;
      }
      return this.idleEnabled;
    }

    /* ======================================================================
       ACTION TRIGGERS (Blink, LookAt, Bounce, Wobble)
       ====================================================================== */
    blink() {
      this.isBlinking = true;
      this.blinkProgress = 0;
    }

    lookAt(target, yVal = null) {
      if (typeof target === 'string') {
        const dir = target.trim().toLowerCase();
        const map = {
          left:        { x: -0.75, y: 0.0 },
          right:       { x: 0.75,  y: 0.0 },
          up:          { x: 0.0,   y: -0.75 },
          down:        { x: 0.0,   y: 0.75 },
          center:      { x: 0.0,   y: 0.0 },
          'up-left':   { x: -0.6,  y: -0.6 },
          'up-right':  { x: 0.6,   y: -0.6 },
          'down-left': { x: -0.6,  y: 0.6 },
          'down-right':{ x: 0.6,   y: 0.6 }
        };
        const coords = map[dir] || map.center;
        this.setParameters({ eyeX: coords.x, eyeY: coords.y });
      } else if (typeof target === 'object' && target !== null) {
        this.setParameters({
          eyeX: target.x !== undefined ? target.x : 0,
          eyeY: target.y !== undefined ? target.y : 0
        });
      } else if (typeof target === 'number') {
        this.setParameters({
          eyeX: target,
          eyeY: yVal !== null ? yVal : this.params.eyeY
        });
      }
      this.manualGazeOverride = true;
      this.manualGazeTimer = 4.0;
    }

    bounce(strength = 1.0) {
      this.impulseBounceVel = 6.5 * clamp(strength, 0.2, 2.0);
    }

    wobble(strength = 1.0) {
      this.impulseWobble = 1.0 * clamp(strength, 0.2, 2.0);
      this.impulseWobblePhase = 0;
    }

    /* ======================================================================
       STILL MODE
       Freeze the loop after a fixed number of frames. The character keeps
       rendering — it just stops moving — which gives a deterministic pose
       for contact sheets, screenshots and visual-regression tooling.
       ====================================================================== */
    freezeAfter(frames = 90) {
      this.stillMode = true;
      this.stillFramesLeft = Math.max(1, Math.floor(Number(frames) || 90));
      return this.getState();
    }

    resumeAnimation() {
      this.stillMode = false;
      this.stillFramesLeft = 0;
      this._startLoop();
      return this.getState();
    }

    /* ======================================================================
       60FPS ANIMATION LOOP
       ====================================================================== */
    _startLoop() {
      if (this.loopRunning) return;
      this.loopRunning = true;

      const tick = (now) => {
        const rawDt = (now - this.lastFrameTime) / 1000;
        this.lastFrameTime = now;
        const dt = Math.min(rawDt, 0.05); // Cap delta time to prevent tab-switch jumps
        try {
          this._update(dt);
        } catch (err) {
          console.error('[Sprout Animation Frame Error]:', err);
        }

        if (this.stillMode) {
          this.stillFramesLeft -= 1;
          if (this.stillFramesLeft <= 0) {
            this.loopRunning = false;
            return;
          }
        }
        requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }

    _update(dt) {
      const d = this.dom;
      if (!d['sprout-svg']) return;

      const motionScale = this.reducedMotion ? 0.15 : 1.0;
      const animSpeed = this.params.animationSpeed;
      const effectiveDt = dt * animSpeed;
      this.time += effectiveDt;

      const preset = EMOTIONS[this.params.emotion] || EMOTIONS.idle;
      const intensity = this.params.emotionIntensity;
      const lerpFactor = 1 - Math.exp(-9.5 * this.params.transitionSpeed * dt);

      // 1. Autonomous Blinking (only while idle behaviour is enabled)
      if (this.idleEnabled) {
        this.blinkTimer -= dt * this.params.blinkSpeed;
        if (this.blinkTimer <= 0 && !this.isBlinking) {
          this.blink();
          this.blinkTimer = 2.4 + Math.random() * 3.6;
        }
      }
      if (this.isBlinking) {
        const halfDur = Math.max(0.03, this.params.blinkDuration * 0.5);
        this.blinkProgress += dt / halfDur;
        if (this.blinkProgress >= 2.0) {
          this.blinkProgress = 0;
          this.isBlinking = false;
        }
      }
      const blinkAmount = this.isBlinking
        ? (this.blinkProgress <= 1 ? this.blinkProgress : 2 - this.blinkProgress)
        : 0;

      // 2. Autonomous Idle Eye Gaze Drift (when not overridden by user/API)
      if (this.manualGazeOverride) {
        this.manualGazeTimer -= dt;
        if (this.manualGazeTimer <= 0) {
          this.manualGazeOverride = false;
          this.params.eyeX = 0;
          this.params.eyeY = 0;
        }
      } else if (this.idleEnabled) {
        this.idleGazeTimer -= dt;
        if (this.idleGazeTimer <= 0) {
          if (Math.random() < 0.45) {
            this.targetAutoGazeX = 0;
            this.targetAutoGazeY = 0;
          } else {
            this.targetAutoGazeX = (Math.random() - 0.5) * 0.85;
            this.targetAutoGazeY = (Math.random() - 0.5) * 0.55;
          }
          this.params.eyeX = Number(this.targetAutoGazeX.toFixed(2));
          this.params.eyeY = Number(this.targetAutoGazeY.toFixed(2));
          this.idleGazeTimer = 2.2 + Math.random() * 3.5;
        }
      }

      // 2b. Petting chain: fade the flush and fall back to idle when quiet
      if (this.pokeIdleTimer > 0) {
        this.pokeIdleTimer -= dt;
        if (this.pokeIdleTimer <= 0) {
          this.pokeChain = 0;
          this.blushTarget = 0;
          if (this.pokeEmotion && this.params.emotion === this.pokeEmotion) {
            this.setEmotion('idle');
          }
          this.pokeEmotion = null;
        }
      }
      this.blushBoost = lerp(this.blushBoost, this.blushTarget, 1 - Math.exp(-5.5 * dt));

      // 3. Speaking Mouth Modulation (Procedural Syllable + Optional Web Audio Amplitude)
      let targetMouthOpen = this.params.mouthOpenness;
      let dynamicMouthWidth = this.params.mouthWidth;

      if (this.isSpeaking) {
        this.speechTimer += dt;
        if (this.speechDuration > 0 && this.speechTimer >= this.speechDuration) {
          this.stopSpeaking();
        } else {
          let audioEnergy = null;
          if (this.audioAnalyser && this.audioDataArray) {
            this.audioAnalyser.getByteFrequencyData(this.audioDataArray);
            let sum = 0;
            const bins = Math.min(32, this.audioDataArray.length);
            for (let i = 0; i < bins; i++) sum += this.audioDataArray[i];
            audioEnergy = (sum / bins) / 140;
          }

          if (audioEnergy !== null) {
            targetMouthOpen = clamp(audioEnergy * this.params.speakingIntensity * 1.2, 0.05, 1.0);
            dynamicMouthWidth = this.params.mouthWidth * (0.92 + 0.18 * Math.sin(this.speechTimer * 14));
          } else {
            // Natural syllable cadence with brief micro-pauses between phrases
            this.speechPhase += dt * this.params.speakingSpeed * 11.5;
            const phraseEnvelope = Math.sin(this.speechTimer * 2.1 * this.params.speakingSpeed);
            if (phraseEnvelope < -0.78) {
              // Natural breath pause
              targetMouthOpen = 0.06;
            } else {
              const s1 = Math.sin(this.speechPhase);
              const s2 = Math.sin(this.speechPhase * 1.73 + 0.8);
              const syllable = Math.max(0, 0.55 + 0.45 * (s1 * 0.65 + s2 * 0.35));
              targetMouthOpen = clamp(syllable * this.params.speakingIntensity, 0.08, 1.0);
              dynamicMouthWidth = this.params.mouthWidth * (0.88 + 0.24 * Math.cos(this.speechPhase * 0.65));
            }
          }
        }
      }

      // 4. Smoothly Interpolate Visual State
      const v = this.currentVisual;
      v.eyeScale = lerp(v.eyeScale, this.params.eyeScale, lerpFactor);
      v.eyeSquashY = lerp(v.eyeSquashY, preset.eyeSquashY, lerpFactor);
      v.topLid = lerp(v.topLid, preset.topLid * Math.min(intensity, 1.25), lerpFactor);
      v.bottomLid = lerp(v.bottomLid, preset.bottomLid * Math.min(intensity, 1.25), lerpFactor);
      v.eyeX = lerp(v.eyeX, this.params.eyeX, lerpFactor);
      v.eyeY = lerp(v.eyeY, this.params.eyeY, lerpFactor);
      v.cheekIntensity = lerp(v.cheekIntensity, this.params.cheekIntensity, lerpFactor);
      v.mouthOpenness = lerp(v.mouthOpenness, targetMouthOpen, Math.min(1, lerpFactor * 1.8));
      v.mouthWidth = lerp(v.mouthWidth, dynamicMouthWidth, Math.min(1, lerpFactor * 1.5));
      v.bodyDroop = lerp(v.bodyDroop, (preset.bodyDroop || 0) * intensity, lerpFactor);
      v.bodyRotation = lerp(v.bodyRotation, this.params.bodyRotation * intensity, lerpFactor);
      v.leafDroop = lerp(v.leafDroop, (preset.leafDroop || 0) * intensity, lerpFactor);
      v.tintOpacity = lerp(v.tintOpacity, (preset.tintOpacity || 0) * Math.min(intensity, 1.3), lerpFactor);

      // 5. Physics Impulses (Bounce & Jelly Wobble)
      this.impulseBounce += this.impulseBounceVel * dt;
      this.impulseBounceVel -= this.impulseBounce * 55 * dt; // spring restoring force
      this.impulseBounceVel *= Math.exp(-5.5 * dt);        // damping

      if (this.impulseWobble > 0.001) {
        this.impulseWobblePhase += dt * 18;
        this.impulseWobble *= Math.exp(-4.2 * dt);
      } else {
        this.impulseWobble = 0;
      }

      // 6. Compute Continuous Organic Body Motion
      const t = this.time;
      const bounceAmp = this.params.bodyBounce * motionScale;
      const squishAmp = this.params.bodySquish * motionScale;
      const wobbleAmp = this.params.bodyWobble * motionScale;
      const shakeAmp = (preset.bodyShake || 0) * intensity * motionScale;

      // Breathing & bouncing cycle
      const breathWave = Math.sin(t * 2.4);
      const bounceWave = Math.abs(Math.sin(t * 3.6));
      const verticalBounce = -bounceWave * 14 * bounceAmp - Math.max(0, this.impulseBounce) * 18;
      const shakeX = shakeAmp > 0 ? Math.sin(t * 46) * 4.5 * shakeAmp : 0;

      // Volume-preserving jelly squash & stretch
      const wobbleWave = Math.sin(t * 3.1) * 0.024 * wobbleAmp
                       + Math.sin(this.impulseWobblePhase) * 0.075 * this.impulseWobble;
      const squishDelta = breathWave * 0.025 * squishAmp
                        + (bounceWave - 0.5) * 0.04 * bounceAmp
                        + this.impulseBounce * 0.14
                        - (v.bodyDroop * 0.0045);

      const scaleX = 1 + squishDelta + wobbleWave;
      const scaleY = 1 - squishDelta * 0.92 - wobbleWave * 0.5;
      const skewX = Math.sin(t * 2.1) * 1.4 * wobbleAmp + Math.sin(this.impulseWobblePhase) * 4.5 * this.impulseWobble;
      const totalRot = v.bodyRotation + Math.sin(t * 1.7) * 1.2 * wobbleAmp;

      // Apply transform to Character Rig (pivot at 300, 392)
      d['character-inner'].setAttribute(
        'transform',
        `translate(${(shakeX).toFixed(2)}, ${(verticalBounce).toFixed(2)}) ` +
        `rotate(${totalRot.toFixed(2)} 300 392) ` +
        `translate(300, 392) scale(${scaleX.toFixed(4)}, ${scaleY.toFixed(4)}) skewX(${skewX.toFixed(2)}) translate(-300, -392)`
      );

      // Ground contact shadow reacts inversely to bounce height
      const shadowScale = clamp(1 + verticalBounce * 0.006 + squishDelta * 0.5, 0.72, 1.2);
      d['ground-shadow'].setAttribute(
        'transform',
        `translate(300, 396) scale(${shadowScale.toFixed(3)}, 1) translate(-300, -396)`
      );

      // Emotion body tint
      d['body-emotion-tint'].setAttribute('opacity', v.tintOpacity.toFixed(3));

      // 7. Crown & Leaves Independent Animation
      const leafSwayAmp = this.params.leafSway * motionScale;
      const leafWaveAmp = (preset.leafWave || 0) * intensity * motionScale;
      const leftLeafAngle = Math.sin(t * 2.6) * 6.5 * leafSwayAmp
                          - v.leafDroop
                          + Math.sin(t * 9.5) * 16 * leafWaveAmp;
      const rightLeafAngle = Math.cos(t * 2.6 + 0.4) * 6.5 * leafSwayAmp
                           + v.leafDroop
                           - Math.sin(t * 9.5 + 0.5) * 16 * leafWaveAmp;
      const stemTilt = Math.sin(t * 2.2) * 3.0 * leafSwayAmp;

      d['sprout-plant'].setAttribute('transform', `translate(301, 139) rotate(${stemTilt.toFixed(2)})`);
      d['leaf-left'].setAttribute('transform', `translate(1, -39) rotate(${leftLeafAngle.toFixed(2)})`);
      d['leaf-right'].setAttribute('transform', `translate(1, -39) rotate(${rightLeafAngle.toFixed(2)})`);

      // 8. Face Tracking Offset (3D illusion when looking around)
      const faceOffsetX = v.eyeX * 7.5;
      const faceOffsetY = v.eyeY * 5.0;
      d['face-group'].setAttribute('transform', `translate(${faceOffsetX.toFixed(2)}, ${faceOffsetY.toFixed(2)})`);

      // 9. Eyes & Eyelids Update
      const effectiveEyeScaleY = v.eyeScale * v.eyeSquashY * (1 - blinkAmount * 0.92);
      const effectiveEyeScaleX = v.eyeScale * (1 + blinkAmount * 0.08);

      ['left', 'right'].forEach((side) => {
        const baseX = side === 'left' ? 250 : 350;
        const eyeG = d[`eye-${side}-group`];
        eyeG.setAttribute(
          'transform',
          `translate(${baseX}, 262) scale(${effectiveEyeScaleX.toFixed(3)}, ${effectiveEyeScaleY.toFixed(3)})`
        );

        // Pupil / Highlight directional offset inside eye
        const hlX = v.eyeX * 4.5;
        const hlY = v.eyeY * 4.0;
        d[`eye-${side}-highlights`].setAttribute('transform', `translate(${hlX.toFixed(2)}, ${hlY.toFixed(2)})`);

        // Eyelids
        const topH = clamp(v.topLid, 0, 26);
        const botH = clamp(v.bottomLid, 0, 24);
        d[`eyelid-${side}-top`].setAttribute('height', topH.toFixed(1));
        d[`eyelid-${side}-bottom`].setAttribute('y', (24 - botH).toFixed(1));
        d[`eyelid-${side}-bottom`].setAttribute('height', botH.toFixed(1));
      });

      // Heart eyes pulse in Love emotion
      if (preset.eyeMode === 'hearts') {
        const heartPulse = 0.82 + Math.sin(t * 7.5) * 0.12 * motionScale;
        d['eye-left-heart'].setAttribute('transform', `scale(${heartPulse.toFixed(3)})`);
        d['eye-right-heart'].setAttribute('transform', `scale(${heartPulse.toFixed(3)})`);
      }

      // 10. Cheeks Blush Update (petting deepens the flush toward red)
      const blush = clamp(this.blushBoost, 0, 1);
      const cheekColor = mixHex(CHEEK_BASE_COLOR, CHEEK_RED_COLOR, blush * 0.92);
      const cheekOp = clamp(v.cheekIntensity * 0.85 + blush * 0.22, 0, 1);
      const cheekScale = 0.88 + clamp(v.cheekIntensity, 0, 1.5) * 0.16 + blush * 0.20;
      d['cheek-left'].setAttribute('opacity', cheekOp.toFixed(2));
      d['cheek-right'].setAttribute('opacity', cheekOp.toFixed(2));
      d['cheek-left'].setAttribute('fill', cheekColor);
      d['cheek-right'].setAttribute('fill', cheekColor);
      d['cheek-left'].setAttribute('transform', `translate(235, 297) scale(${cheekScale.toFixed(2)}) translate(-235, -297)`);
      d['cheek-right'].setAttribute('transform', `translate(365, 297) scale(${cheekScale.toFixed(2)}) translate(-365, -297)`);

      // 10b. Whole-body flush while being petted
      if (d['body-blush-tint']) {
        d['body-blush-tint'].setAttribute('opacity', (blush * 0.20).toFixed(3));
      }

      // 11. Mouth Geometry Update (Independent of Body/Eyes)
      const openVal = clamp(v.mouthOpenness, 0, 1);
      const mWidth = clamp(v.mouthWidth, 0.5, 1.6);
      d['mouth-group'].setAttribute('transform', `translate(300, 297) scale(${mWidth.toFixed(3)}, 1)`);

      if (openVal > 0.06) {
        d['mouth-line'].setAttribute('opacity', '0');
        d['mouth-open-group'].setAttribute('opacity', '1');
        if (d['mouth-line-ghost']) d['mouth-line-ghost'].setAttribute('opacity', '0');

        const halfW = preset.mouthType === 'openO' || preset.mouthType === 'sleepO' ? 10 : 15;
        const depth = 4 + openVal * 20;
        const topCurve = (preset.mouthType === 'thirstyPant' || preset.mouthType === 'wavySad') ? -4 : -2;

        d['mouth-cavity'].setAttribute(
          'd',
          `M ${-halfW} -2 Q 0 ${topCurve} ${halfW} -2 C ${halfW} ${depth.toFixed(1)}, ${-halfW} ${depth.toFixed(1)}, ${-halfW} -2 Z`
        );
        const tongueY = Math.max(3, depth * 0.54);
        const tongueRy = clamp(openVal * 5.2, 1.5, 5.2);
        d['mouth-tongue'].setAttribute('cy', tongueY.toFixed(1));
        d['mouth-tongue'].setAttribute('ry', tongueRy.toFixed(1));
      } else {
        d['mouth-line'].setAttribute('opacity', '1');
        d['mouth-open-group'].setAttribute('opacity', '0');
      }

      // 12. Particle Effects Animation (Tears, Zzz, Hearts, Sparkles)
      if (d['fx-tears'].getAttribute('opacity') === '1') {
        const drop1 = (t * 28) % 28;
        const drop2 = ((t + 0.5) * 28) % 28;
        d['tear-drop-l1'].setAttribute('transform', `translate(0, ${drop1.toFixed(1)})`);
        d['tear-drop-l2'].setAttribute('transform', `translate(0, ${drop2.toFixed(1)})`);
        d['tear-drop-r1'].setAttribute('transform', `translate(0, ${drop1.toFixed(1)})`);
        d['tear-drop-r2'].setAttribute('transform', `translate(0, ${drop2.toFixed(1)})`);
      }

      if (d['fx-zzz'].getAttribute('opacity') === '1') {
        const zOff1 = (t * 14) % 22;
        const zOff2 = ((t + 0.6) * 14) % 22;
        const zOff3 = ((t + 1.2) * 14) % 22;
        d['zzz-1'].setAttribute('transform', `translate(${(zOff1 * 0.3).toFixed(1)}, ${(-zOff1).toFixed(1)})`);
        d['zzz-2'].setAttribute('transform', `translate(${(zOff2 * 0.3).toFixed(1)}, ${(-zOff2).toFixed(1)})`);
        d['zzz-3'].setAttribute('transform', `translate(${(zOff3 * 0.3).toFixed(1)}, ${(-zOff3).toFixed(1)})`);
      }

      if (d['fx-hearts'].getAttribute('opacity') === '1') {
        const h1 = Math.sin(t * 3.2) * 7;
        const h2 = Math.cos(t * 3.2) * 7;
        d['float-heart-1'].setAttribute('transform', `translate(0, ${h1.toFixed(1)})`);
        d['float-heart-2'].setAttribute('transform', `translate(0, ${h2.toFixed(1)})`);
      }

      if (d['fx-sparkles'].getAttribute('opacity') === '1') {
        const s1 = 0.75 + Math.sin(t * 8) * 0.3;
        const s2 = 0.75 + Math.cos(t * 8) * 0.3;
        d['sparkle-1'].setAttribute('transform', `translate(192, 207) scale(${s1.toFixed(2)}) translate(-192, -207)`);
        d['sparkle-2'].setAttribute('transform', `translate(412, 214) scale(${s2.toFixed(2)}) translate(-412, -214)`);
      }
    }
  }

  global.SproutEngine = SproutEngine;
})(window);

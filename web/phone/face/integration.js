/**
 * SPROUT — Global JavaScript API, FastAPI WebSocket Bridge & Developer Panel
 */
(function (global) {
  'use strict';

  const { PARAMETER_SPECS, EMOTIONS } = global.SproutEmotions;
  const engine = new global.SproutEngine();

  /* ========================================================================
     1. MODULAR PYTHON FASTAPI WEBSOCKET CLIENT (Optional, Disabled by Default)
     ======================================================================== */
  class SproutWebSocketBridge {
    constructor(sproutEngine) {
      this.engine = sproutEngine;
      this.socket = null;
      this.url = 'ws://localhost:8000/ws/sprout';
      this.enabled = false;
      this.reconnectDelay = 2000;
      this.reconnectTimer = null;
    }

    connect(url) {
      if (url) this.url = url;
      this.enabled = true;
      this._openSocket();
    }

    disconnect() {
      this.enabled = false;
      if (this.reconnectTimer) {
        clearTimeout(this.reconnectTimer);
        this.reconnectTimer = null;
      }
      if (this.socket) {
        this.socket.close();
        this.socket = null;
      }
    }

    _openSocket() {
      if (!this.enabled) return;
      try {
        this.socket = new WebSocket(this.url);

        this.socket.onopen = () => {
          console.info('[Sprout WS] Connected to', this.url);
          /* The handshake tells the backend what this browser can do:
             the live state, the full parameter schema (so a terminal can
             list and edit any slider) and the emotion catalogue. */
          this.send({
            type: 'client_ready',
            state: this.engine.getState(),
            parameterSpecs: PARAMETER_SPECS,
            emotions: Object.keys(EMOTIONS).map((key) => ({
              key: key,
              label: EMOTIONS[key].label,
              category: EMOTIONS[key].category
            }))
          });
        };

        this.socket.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            this.handleMessage(msg);
          } catch (err) {
            console.warn('[Sprout WS] Invalid JSON message:', event.data);
          }
        };

        this.socket.onclose = () => {
          if (this.enabled) {
            this.reconnectTimer = setTimeout(() => this._openSocket(), this.reconnectDelay);
          }
        };

        this.socket.onerror = (err) => {
          console.warn('[Sprout WS] Socket error:', err);
        };
      } catch (err) {
        console.warn('[Sprout WS] Failed to initialize WebSocket:', err);
      }
    }

    send(payload) {
      if (this.socket && this.socket.readyState === WebSocket.OPEN) {
        this.socket.send(JSON.stringify(payload));
      }
    }

    /**
     * Processes structured JSON messages from the future Python FastAPI backend.
     */
    handleMessage(msg) {
      if (!msg || typeof msg !== 'object') return;

      switch (msg.type) {
        case 'emotion':
          this.engine.setEmotion(msg.emotion, {
            intensity: msg.intensity !== undefined ? msg.intensity : undefined
          });
          break;

        case 'speech_start':
          if (msg.emotion) {
            this.engine.setEmotion(msg.emotion, {
              intensity: msg.intensity !== undefined ? msg.intensity : undefined,
              keepSpeaking: true
            });
          }
          this.engine.speak({
            intensity: msg.speakingIntensity,
            speed: msg.speakingSpeed,
            duration: msg.duration
          });
          break;

        case 'speech_end':
          this.engine.stopSpeaking();
          break;

        case 'look':
          if (msg.direction !== undefined) {
            this.engine.lookAt(msg.direction);
          } else if (msg.x !== undefined || msg.y !== undefined) {
            this.engine.lookAt({ x: msg.x || 0, y: msg.y || 0 });
          }
          break;

        case 'parameters':
          if (msg.parameters && typeof msg.parameters === 'object') {
            this.engine.setParameters(msg.parameters);
          }
          break;

        case 'action':
          if (msg.action === 'blink') this.engine.blink();
          if (msg.action === 'bounce') this.engine.bounce(msg.strength || 1.0);
          if (msg.action === 'wobble') this.engine.wobble(msg.strength || 1.0);
          if (msg.action === 'reset') this.engine.resetParameters();
          break;

        default:
          console.warn('[Sprout WS] Unhandled message type:', msg.type);
      }
    }
  }

  const wsBridge = new SproutWebSocketBridge(engine);

  /* ========================================================================
     2. CLEAN GLOBAL JAVASCRIPT API: window.Sprout
     ======================================================================== */
  const SproutAPI = {
    setEmotion(emotion, options) {
      return engine.setEmotion(emotion, options);
    },

    speak(options) {
      return engine.speak(options);
    },

    stopSpeaking() {
      return engine.stopSpeaking();
    },

    setSpeaking(isSpeaking, options) {
      return engine.setSpeaking(isSpeaking, options);
    },

    setSpeakingIntensity(value) {
      return engine.setSpeakingIntensity(value);
    },

    setSpeakingSpeed(value) {
      return engine.setSpeakingSpeed(value);
    },

    setMouthOpenness(value) {
      return engine.setMouthOpenness(value);
    },

    setTransitionSpeed(value) {
      return engine.setTransitionSpeed(value);
    },

    setIntensity(value) {
      return engine.setParameters({ emotionIntensity: value });
    },

    setAnimationSpeed(value) {
      return engine.setParameters({ animationSpeed: value });
    },

    setParameters(params) {
      return engine.setParameters(params);
    },

    resetParameters() {
      return engine.resetParameters();
    },

    savePreset() {
      return engine.savePreset();
    },

    restorePreset() {
      return engine.restorePreset();
    },

    lookAt(directionOrCoords, y) {
      return engine.lookAt(directionOrCoords, y);
    },

    blink() {
      return engine.blink();
    },

    /**
     * Pet Sprout. Each tap makes it react and blush; tapping again within
     * ~2.6 seconds deepens the flush (pink → red). Going quiet returns it
     * to idle on its own. Ideal for a capacitive touch sensor on the rover.
     */
    poke() {
      return engine.poke();
    },

    bounce(strength) {
      return engine.bounce(strength);
    },

    wobble(strength) {
      return engine.wobble(strength);
    },

    /**
     * freezeAfter(frames) — stop the animation loop after `frames` more frames.
     * The character keeps rendering but stops moving, giving a deterministic
     * pose. Used by the contact sheet and by screenshot / visual-regression
     * tooling. Also reachable as index.html?still=1
     */
    freezeAfter(frames) {
      return engine.freezeAfter(frames);
    },

    /**
     * resumeAnimation() — start the animation loop again after freezeAfter().
     */
    resumeAnimation() {
      return engine.resumeAnimation();
    },

    /**
     * setIdle(true)  → return Sprout to the idle state and re-enable its
     *                   autonomous life (random blinking, gaze drift).
     * setIdle(false) → keep the current expression but freeze the autonomous
     *                   behaviour (useful while the robot is being driven).
     */
    setIdle(active = true) {
      engine.setIdleEnabled(!!active);
      if (active) {
        return engine.setEmotion('idle');
      }
      return engine.getState();
    },

    getState() {
      return engine.getState();
    },

    on(event, callback) {
      return engine.on(event, callback);
    },

    off(event, callback) {
      return engine.off(event, callback);
    },

    // Audio & WebSocket Integration Helpers
    attachAudioSource(audioElementOrNode, audioCtx) {
      return engine.attachAudioSource(audioElementOrNode, audioCtx);
    },

    detachAudioSource() {
      return engine.detachAudioSource();
    },

    handleServerMessage(message) {
      return wsBridge.handleMessage(message);
    },

    connectServer(url) {
      return wsBridge.connect(url);
    },

    disconnectServer() {
      return wsBridge.disconnect();
    }
  };

  // Also expose global convenience functions mentioned in specification
  global.setSpeaking = (val, opts) => SproutAPI.setSpeaking(val, opts);
  global.setSpeakingIntensity = (val) => SproutAPI.setSpeakingIntensity(val);
  global.Sprout = SproutAPI;

  /* ========================================================================
     3. DEVELOPER TESTING PANEL CONTROLLER (Hidden by Default)
     ======================================================================== */
  function initDevPanel() {
    const panel = document.getElementById('dev-panel');
    const closeBtn = document.getElementById('dev-close-btn');
    const cornerTrigger = document.getElementById('dev-corner-trigger');
    const stage = document.getElementById('sprout-stage');

    const statusEmotion = document.getElementById('status-emotion');
    const statusAnim = document.getElementById('status-anim');

    const basicGrid = document.getElementById('basic-emotion-grid');
    const robotGrid = document.getElementById('robot-emotion-grid');
    const sliderList = document.getElementById('param-slider-list');

    if (!panel) return;

    function togglePanel(forceState) {
      const shouldShow = forceState !== undefined ? forceState : panel.classList.contains('hidden');
      panel.classList.toggle('hidden', !shouldShow);
    }

    // Keyboard shortcut: 'D' or '`' (backtick) toggles panel
    document.addEventListener('keydown', (e) => {
      if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA') return;
      if (e.key === 'd' || e.key === 'D' || e.key === '`') {
        e.preventDefault();
        togglePanel();
      } else if (e.key === 'Escape' && !panel.classList.contains('hidden')) {
        togglePanel(false);
      }
    });

    // Touch-friendly iOS shortcuts:
    // 1) Three-finger tap anywhere on screen
    document.addEventListener('touchstart', (e) => {
      if (e.touches && e.touches.length === 3) {
        e.preventDefault();
        togglePanel();
      }
    }, { passive: false });

    // 2) Double-tap or 600ms press in invisible top-right corner
    let cornerPressTimer = null;
    cornerTrigger.addEventListener('pointerdown', () => {
      cornerPressTimer = setTimeout(() => togglePanel(), 550);
    });
    cornerTrigger.addEventListener('pointerup', () => clearTimeout(cornerPressTimer));
    cornerTrigger.addEventListener('dblclick', () => togglePanel());
    closeBtn.addEventListener('click', () => togglePanel(false));

    // Direct tap on Sprout pets it: it reacts, blushes, and the flush deepens
    // with every extra tap inside the chain window before it drifts back to idle.
    stage.addEventListener('click', (e) => {
      if (panel.contains(e.target) || e.target === cornerTrigger) return;
      SproutAPI.poke();
    });

    // Tab switching
    document.querySelectorAll('.dev-tab').forEach((tab) => {
      tab.addEventListener('click', () => {
        document.querySelectorAll('.dev-tab').forEach((t) => t.classList.remove('active'));
        document.querySelectorAll('.dev-tab-content').forEach((c) => c.classList.remove('active'));
        tab.classList.add('active');
        const target = document.getElementById(tab.dataset.tab);
        if (target) target.classList.add('active');
      });
    });

    // Populate all 25 Emotion Buttons
    const emotionButtons = {};
    Object.keys(EMOTIONS).forEach((key) => {
      const emo = EMOTIONS[key];
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'emo-btn' + (key === 'idle' ? ' active' : '');
      btn.textContent = emo.label;
      btn.dataset.emotion = key;
      btn.addEventListener('click', () => {
        SproutAPI.setEmotion(key);
      });
      emotionButtons[key] = btn;

      if (emo.category === 'basic') {
        basicGrid.appendChild(btn);
      } else {
        robotGrid.appendChild(btn);
      }
    });

    // Populate Live Sliders for Every Numeric Parameter
    const sliderElements = {};
    Object.keys(PARAMETER_SPECS).forEach((key) => {
      const spec = PARAMETER_SPECS[key];
      if (spec.type !== 'number') return;

      const item = document.createElement('div');
      item.className = 'slider-item';

      const header = document.createElement('div');
      header.className = 'slider-header';

      const nameSpan = document.createElement('span');
      nameSpan.textContent = spec.label || key;

      const valSpan = document.createElement('span');
      valSpan.className = 'slider-val';
      valSpan.textContent = Number(spec.default).toFixed(2);

      header.appendChild(nameSpan);
      header.appendChild(valSpan);

      const input = document.createElement('input');
      input.type = 'range';
      input.min = spec.min;
      input.max = spec.max;
      input.step = spec.step;
      input.value = spec.default;

      input.addEventListener('input', () => {
        const v = parseFloat(input.value);
        valSpan.textContent = v.toFixed(2);
        SproutAPI.setParameters({ [key]: v });
      });

      item.appendChild(header);
      item.appendChild(input);
      sliderList.appendChild(item);

      sliderElements[key] = { input, valSpan };
    });

    // Action Buttons
    const speakBtn = document.getElementById('btn-toggle-speak');
    speakBtn.addEventListener('click', () => {
      const state = SproutAPI.getState();
      if (state.isSpeaking) {
        SproutAPI.stopSpeaking();
      } else {
        SproutAPI.speak();
      }
    });

    document.getElementById('btn-idle').addEventListener('click', () => SproutAPI.setIdle(true));
    document.getElementById('btn-poke').addEventListener('click', () => SproutAPI.poke());
    document.getElementById('btn-blink').addEventListener('click', () => SproutAPI.blink());
    document.getElementById('btn-bounce').addEventListener('click', () => SproutAPI.bounce(1.0));
    document.getElementById('btn-leaf').addEventListener('click', () => {
      SproutAPI.setParameters({ leafSway: 1.35 });
      SproutAPI.wobble(0.9);
    });
    document.getElementById('btn-random').addEventListener('click', () => {
      const keys = Object.keys(EMOTIONS);
      const current = SproutAPI.getState().emotion;
      const pool = keys.filter((k) => k !== current);
      const pick = pool[Math.floor(Math.random() * pool.length)];
      SproutAPI.setEmotion(pick);
    });
    document.getElementById('btn-reset').addEventListener('click', () => SproutAPI.resetParameters());
    document.getElementById('btn-save-preset').addEventListener('click', () => {
      SproutAPI.savePreset();
      statusAnim.textContent = 'Preset Saved';
    });
    document.getElementById('btn-restore-preset').addEventListener('click', () => {
      SproutAPI.restorePreset();
      statusAnim.textContent = 'Preset Restored';
    });

    // WebSocket Test Controls
    const wsUrlInput = document.getElementById('ws-url-input');
    const wsConnectBtn = document.getElementById('btn-ws-connect');
    let wsConnected = false;
    wsConnectBtn.addEventListener('click', () => {
      if (!wsConnected) {
        SproutAPI.connectServer(wsUrlInput.value.trim());
        wsConnectBtn.textContent = 'Disconnect Server';
        wsConnectBtn.classList.add('speaking-active');
        wsConnected = true;
      } else {
        SproutAPI.disconnectServer();
        wsConnectBtn.textContent = 'Connect WebSocket';
        wsConnectBtn.classList.remove('speaking-active');
        wsConnected = false;
      }
    });

    // Sync UI with Engine State Changes
    function syncUI(state) {
      const emoObj = EMOTIONS[state.emotion] || EMOTIONS.idle;
      statusEmotion.textContent = emoObj.label;
      statusAnim.textContent = state.isSpeaking ? 'Speaking + Active' : 'Active (60fps)';

      Object.keys(emotionButtons).forEach((k) => {
        emotionButtons[k].classList.toggle('active', k === state.emotion);
      });

      Object.keys(sliderElements).forEach((k) => {
        if (state[k] !== undefined) {
          sliderElements[k].input.value = state[k];
          sliderElements[k].valSpan.textContent = Number(state[k]).toFixed(2);
        }
      });

      speakBtn.textContent = state.isSpeaking ? 'Stop Speaking' : 'Start Speaking';
      speakBtn.classList.toggle('speaking-active', state.isSpeaking);
    }

    engine.on('parametersChanged', syncUI);
    engine.on('speakingStarted', () => syncUI(SproutAPI.getState()));
    engine.on('speakingEnded', () => syncUI(SproutAPI.getState()));
    syncUI(SproutAPI.getState());

    /* Deep-link support (useful for the rover kiosk and for automated audits):
         index.html?emotion=angry        → opens directly in that emotion
         index.html?emotion=angry&panel=1 → also opens the developer panel
         index.html?still=1              → freezes the loop after ~1.5 s so the
                                          character settles into a deterministic
                                          pose (contact sheets, screenshots)
       Unknown names fall back to idle without breaking the page.            */
    try {
      const params = new URLSearchParams(window.location.search);
      const deepEmotion = params.get('emotion');
      if (deepEmotion) {
        SproutAPI.setEmotion(deepEmotion);
        syncUI(SproutAPI.getState());
      }
      if (params.get('panel') === '1') togglePanel(true);
      if (params.get('still') === '1') SproutAPI.freezeAfter(90);
    } catch (err) {
      /* older browsers without URLSearchParams — ignore */
    }
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initDevPanel);
  } else {
    initDevPanel();
  }
})(window);

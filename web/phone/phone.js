/**
 * SPROUT Phone Client — Vector Face Display, Camera & Microphone Transport.
 * Strictly presents Sprout's vector face, active Listening badge, and speech captions.
 */

(function () {
  "use strict";

  // Elements
  const startOverlay = document.getElementById("start-overlay");
  const characterContainer = document.getElementById("character-container");
  const listeningIndicator = document.getElementById("listening-indicator");
  const speechCaption = document.getElementById("speech-caption");
  const hiddenVideo = document.getElementById("hidden-video");

  let ws = null;
  let audioCtx = null;
  let mediaStream = null;
  let audioProcessor = null;
  let cameraTimer = null;
  let pingTimer = null;
  let isMutedForPlayback = false;
  let captionFadeTimeout = null;

  // 1. Initialize Sprout Animation Engine immediately
  function initSproutEngine() {
    if (window.Sprout) return;
    try {
      if (window.SproutEngine) {
        window.Sprout = new window.SproutEngine();
        window.Sprout.setEmotion("idle", 0.5);
        console.log("SproutEngine successfully initialized.");
      }
    } catch (err) {
      console.error("Failed to initialize SproutEngine:", err);
    }
  }

  // Auto-start animation on script load
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initSproutEngine);
  } else {
    initSproutEngine();
  }

  // Petting interaction: Tapping character triggers poke/blush reaction
  if (characterContainer) {
    characterContainer.addEventListener("click", () => {
      if (window.Sprout && typeof window.Sprout.poke === "function") {
        window.Sprout.poke();
      }
    });
  }

  // 2. Initial Tap to Start (Synchronous getUserMedia & AudioContext inside user gesture)
  let isStarted = false;
  async function handleStart(e) {
    if (isStarted) return;
    isStarted = true;
    if (e && e.type === "touchstart") {
      e.preventDefault();
    }
    if (startOverlay) {
      startOverlay.style.display = "none";
    }
    initSproutEngine();
    if (window.Sprout) {
      window.Sprout.bounce(1.0);
      window.Sprout.setEmotion("happy", 1.0);
    }

    // A. Synchronously initialize AudioContext inside user gesture
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (AudioContextClass) {
      try {
        audioCtx = new AudioContextClass();
        if (audioCtx.state === "suspended") {
          audioCtx.resume();
        }
      } catch (acErr) {
        console.warn("AudioContext setup warning:", acErr);
      }
    }

    // B. Synchronously call getUserMedia in the user gesture tick (NO await before this call)
    let userMediaPromise = null;
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      const constraints = {
        video: {
          facingMode: "user",
          width: { ideal: 1280, max: 1280 },
          height: { ideal: 720, max: 720 },
        },
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      };

      userMediaPromise = navigator.mediaDevices.getUserMedia(constraints).catch(async (primaryErr) => {
        console.warn("High-res getUserMedia failed, trying fallback:", primaryErr);
        try {
          return await navigator.mediaDevices.getUserMedia({ video: true, audio: true });
        } catch (fbErr) {
          console.warn("Video+audio fallback failed, trying video only:", fbErr);
          try {
            return await navigator.mediaDevices.getUserMedia({ video: true });
          } catch (vidErr) {
            console.error("All getUserMedia attempts failed:", vidErr);
            throw vidErr;
          }
        }
      });
    }

    // C. Connect WebSocket transport
    connectWebSocket();

    // D. Ingest camera & microphone tracks once user grants permission
    if (userMediaPromise) {
      try {
        mediaStream = await userMediaPromise;
        console.log("Media capture active:", mediaStream.getTracks().map(t => `${t.kind}:${t.label}`).join(", "));

        hiddenVideo.setAttribute("playsinline", "");
        hiddenVideo.setAttribute("webkit-playsinline", "");
        hiddenVideo.muted = true;
        hiddenVideo.srcObject = mediaStream;
        await hiddenVideo.play().catch((e) => console.warn("Hidden video play error:", e));

        if (mediaStream.getAudioTracks().length > 0) {
          setupMicrophoneCapture(mediaStream);
        }
        if (mediaStream.getVideoTracks().length > 0) {
          startCameraStream();
        }
      } catch (mediaErr) {
        console.warn("Media capture permission error (proceeding without camera/mic):", mediaErr);
      }
    }
  }

  window.handleStart = handleStart;

  if (startOverlay) {
    startOverlay.addEventListener("click", handleStart);
    startOverlay.addEventListener("touchstart", handleStart, { passive: false });
    startOverlay.addEventListener("pointerdown", handleStart);
  }

  const tapBtn = document.querySelector("#start-overlay .tap-btn");
  if (tapBtn) {
    tapBtn.addEventListener("click", handleStart);
    tapBtn.addEventListener("touchstart", handleStart, { passive: false });
    tapBtn.addEventListener("pointerdown", handleStart);
  }

  // 3. AudioWorklet / ScriptProcessor microphone capture (16 kHz mono Int16 PCM)
  function setupMicrophoneCapture(stream) {
    if (!audioCtx) return;
    try {
      const source = audioCtx.createMediaStreamSource(stream);
      // Use bufferSize 2048 or 4096 to resample to 16kHz
      const bufferSize = 2048;
      audioProcessor = audioCtx.createScriptProcessor(bufferSize, 1, 1);

      audioProcessor.onaudioprocess = (e) => {
        if (!ws || ws.readyState !== WebSocket.OPEN || isMutedForPlayback) {
          return;
        }
        const inputData = e.inputBuffer.getChannelData(0);
        const inputSampleRate = audioCtx.sampleRate;
        const targetSampleRate = 16000;

        // Downsample to 16kHz if needed
        let resampled;
        if (inputSampleRate === targetSampleRate) {
          resampled = inputData;
        } else {
          const ratio = inputSampleRate / targetSampleRate;
          const newLength = Math.round(inputData.length / ratio);
          resampled = new Float32Array(newLength);
          for (let i = 0; i < newLength; i++) {
            resampled[i] = inputData[Math.round(i * ratio)] || 0.0;
          }
        }

        // Convert Float32 to Int16 PCM with 0x02 prefix
        const pcmBuffer = new ArrayBuffer(1 + resampled.length * 2);
        const view = new DataView(pcmBuffer);
        view.setUint8(0, 0x02); // 0x02 = Audio packet prefix

        for (let i = 0; i < resampled.length; i++) {
          const s = Math.max(-1, Math.min(1, resampled[i]));
          view.setInt16(1 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true); // Little-endian
        }

        ws.send(pcmBuffer);
      };

      source.connect(audioProcessor);
      audioProcessor.connect(audioCtx.destination);
    } catch (err) {
      console.error("Failed to setup microphone capture:", err);
    }
  }

  // 4. Camera capture loop (5 FPS, uncropped native resolution)
  function startCameraStream() {
    const canvas = document.createElement("canvas");
    const ctx = canvas.getContext("2d");

    cameraTimer = setInterval(() => {
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      if (hiddenVideo.videoWidth === 0 || hiddenVideo.videoHeight === 0) return;

      canvas.width = hiddenVideo.videoWidth;
      canvas.height = hiddenVideo.videoHeight;
      ctx.drawImage(hiddenVideo, 0, 0, canvas.width, canvas.height);

      canvas.toBlob(
        (blob) => {
          if (!blob) return;
          blob.arrayBuffer().then((buf) => {
            if (!ws || ws.readyState !== WebSocket.OPEN) return;
            // Prepend 0x01 prefix for Camera frame
            const payload = new Uint8Array(1 + buf.byteLength);
            payload[0] = 0x01;
            payload.set(new Uint8Array(buf), 1);
            ws.send(payload.buffer);
          });
        },
        "image/jpeg",
        0.80
      );
    }, 200); // 5 FPS = 200ms
  }

  // 5. WebSocket connection & reconnect
  function connectWebSocket() {
    const protocol = location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${location.host}/ws/phone`;

    ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      console.log("Connected to SPROUT laptop server.");
      // Announce hello
      ws.send(
        JSON.stringify({
          type: "hello",
          ua: navigator.userAgent,
          screen: `${window.innerWidth}x${window.innerHeight}`,
        })
      );
      if (window.Sprout) {
        window.Sprout.setEmotion("idle", 0.5);
      }
      // Start ping heartbeat
      pingTimer = setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping", t: Date.now() }));
        }
      }, 5000);
    };

    ws.onmessage = (event) => {
      if (typeof event.data === "string") {
        try {
          const msg = JSON.parse(event.data);
          handleServerMessage(msg);
        } catch (e) {
          console.warn("Malformed JSON message from server:", e);
        }
      }
    };

    ws.onclose = () => {
      console.warn("Disconnected from server. Reconnecting in 3s...");
      clearInterval(pingTimer);
      if (window.Sprout) {
        window.Sprout.setEmotion("sleepy", 1.0);
      }
      setTimeout(connectWebSocket, 3000);
    };

    ws.onerror = (err) => {
      console.error("WebSocket error:", err);
    };
  }

  // 6. Handle inbound laptop server commands
  function handleServerMessage(msg) {
    if (!msg || !msg.type) return;

    switch (msg.type) {
      case "listening":
        if (msg.active) {
          listeningIndicator.style.display = "flex";
          if (window.Sprout) window.Sprout.setEmotion("listening", 0.3);
        } else {
          listeningIndicator.style.display = "none";
        }
        break;

      case "speak":
        handleSpeakCommand(msg);
        break;

      case "emotion":
        if (window.Sprout) {
          window.Sprout.setEmotion(msg.emotion, msg.duration || 0.6);
        }
        break;

      case "speech_start":
        if (window.Sprout) {
          window.Sprout.setSpeaking(true);
        }
        if (msg.text) {
          showCaption(msg.text);
        }
        break;

      case "speech_end":
        if (window.Sprout) {
          window.Sprout.setSpeaking(false);
        }
        scheduleCaptionHide();
        break;

      case "look":
        if (window.Sprout && window.Sprout.lookAt) {
          window.Sprout.lookAt(msg.x || 0, msg.y || 0);
        }
        break;

      case "action":
        if (window.Sprout && typeof window.Sprout[msg.action] === "function") {
          window.Sprout[msg.action]();
        }
        break;

      case "parameters":
        if (window.Sprout && window.Sprout.setParameters) {
          window.Sprout.setParameters(msg.parameters);
        }
        break;
    }
  }

  // 7. Play Audio & Display Caption on speak command
  function handleSpeakCommand(msg) {
    const text = msg.text || "";
    const audioUrl = msg.audio_url;
    const speechId = msg.id || `spk_${Date.now()}`;

    // Display exact spoken sentence
    showCaption(text);

    // Emotion update
    if (msg.emotion && window.Sprout) {
      window.Sprout.setEmotion(msg.emotion, 0.4);
    }

    if (window.Sprout) {
      window.Sprout.setSpeaking(true);
    }

    if (!audioUrl) {
      // Silent speech simulation fallback
      const duration = (msg.duration || 2.0) * 1000;
      setTimeout(() => {
        if (window.Sprout) window.Sprout.setSpeaking(false);
        scheduleCaptionHide();
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "audio_ended", id: speechId }));
        }
      }, duration);
      return;
    }

    // Play WAV via AudioContext
    isMutedForPlayback = true; // Mute mic during speaker output
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "audio_started", id: speechId }));
    }

    fetch(audioUrl)
      .then((r) => r.arrayBuffer())
      .then((buf) => audioCtx.decodeAudioData(buf))
      .then((decoded) => {
        const source = audioCtx.createBufferSource();
        source.buffer = decoded;
        source.connect(audioCtx.destination);

        source.onended = () => {
          if (window.Sprout) window.Sprout.setSpeaking(false);
          isMutedForPlayback = false;
          scheduleCaptionHide();
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "audio_ended", id: speechId }));
          }
        };

        source.start(0);
      })
      .catch((err) => {
        console.error("Audio playback error:", err);
        isMutedForPlayback = false;
        if (window.Sprout) window.Sprout.setSpeaking(false);
        scheduleCaptionHide();
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "audio_ended", id: speechId }));
        }
      });
  }

  function showCaption(text) {
    if (captionFadeTimeout) clearTimeout(captionFadeTimeout);
    speechCaption.textContent = text;
    speechCaption.classList.add("visible");
  }

  function scheduleCaptionHide() {
    if (captionFadeTimeout) clearTimeout(captionFadeTimeout);
    captionFadeTimeout = setTimeout(() => {
      speechCaption.classList.remove("visible");
    }, 2000);
  }

  // Initialize character rig on startup
  initSproutEngine();
})();

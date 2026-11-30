/** SPROUT phone head: original face API plus phone camera/microphone ingress. */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const overlay = $("start-overlay");
  const startButton = $("start-button");
  const startStatus = $("start-status");
  const video = $("hidden-video");
  const caption = $("speech-caption");
  const listening = $("listening-indicator");
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  let socket;
  let stream;
  let audioContext;
  let audioNode;
  let cameraTimer;
  let pingTimer;
  let started = false;
  let speaking = false;
  let captionTimer;

  const setEmotion = (name, intensity) => window.Sprout?.setEmotion(name, { intensity });
  const sendJson = (message) => {
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  };

  function connect() {
    const scheme = location.protocol === "https:" ? "wss:" : "ws:";
    socket = new WebSocket(`${scheme}//${location.host}/ws/phone`);
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      sendJson({ type: "hello", ua: navigator.userAgent, screen: `${innerWidth}x${innerHeight}` });
      reportPermissions();
      clearInterval(pingTimer);
      pingTimer = setInterval(() => sendJson({ type: "ping", t: Date.now() }), 5000);
    };
    socket.onmessage = ({ data }) => {
      if (typeof data !== "string") return;
      try { handleServerMessage(JSON.parse(data)); }
      catch (error) { console.warn("Invalid server message", error); }
    };
    socket.onclose = () => {
      clearInterval(pingTimer);
      if (started) setTimeout(connect, 2000);
    };
    socket.onerror = (error) => console.error("Phone WebSocket error", error);
  }

  function reportPermissions() {
    const camera = Boolean(stream?.getVideoTracks().some((track) => track.readyState === "live"));
    const mic = Boolean(stream?.getAudioTracks().some((track) => track.readyState === "live"));
    sendJson({
      type: "permissions", camera, mic, audio: Boolean(audioContext),
      width: video.videoWidth ? Math.min(video.videoWidth, video.videoHeight) : 0,
      height: video.videoHeight ? Math.max(video.videoWidth, video.videoHeight) : 0,
    });
  }

  async function start() {
    if (started) return;
    started = true;
    if (startStatus) startStatus.textContent = "Requesting camera and microphone access…";

    try {
      if (!window.Sprout || !window.SproutEngine) throw new Error("Face animation scripts did not load");
      window.Sprout.resumeAnimation();
      setEmotion("happy", 1);
      window.Sprout.bounce(1);
      if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera and microphone require HTTPS and browser support");

      // Call getUserMedia directly inside the tap handler, before awaiting audio
      // setup. Safari can discard the user gesture after the first await.
      const videoOptions = {
        facingMode: { ideal: "user" },
        aspectRatio: { ideal: 9 / 16 },
        width: { ideal: 720 },
        height: { ideal: 1280 },
      };
      let mediaPromise = navigator.mediaDevices.getUserMedia({
        video: videoOptions,
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
      mediaPromise = mediaPromise.catch((error) => {
        console.warn("Camera and microphone request failed; retrying camera-only", error);
        return navigator.mediaDevices.getUserMedia({ video: videoOptions, audio: false });
      });

      let audioResume = Promise.resolve();
      if (AudioContextClass) {
        audioContext = new AudioContextClass();
        audioResume = audioContext.resume();
      }
      connect();
      await audioResume;
      stream = await mediaPromise;
      if (startStatus) startStatus.textContent = "Starting Sprout…";
      if (overlay) overlay.style.display = "none";
      video.srcObject = stream;
      await video.play();
      if (stream.getAudioTracks().length && audioContext) await startMicrophone();
      if (stream.getVideoTracks().length) startCamera();
      reportPermissions();
      video.addEventListener("loadedmetadata", reportPermissions, { once: true });
    } catch (error) {
      started = false;
      console.error("Phone media startup failed", error);
      sendJson({ type: "permissions", camera: false, mic: false, audio: Boolean(audioContext), error: error.message });
      if (caption) {
        caption.textContent = `Camera or microphone unavailable: ${error.message}`;
        caption.classList.add("visible");
      }
      if (startStatus) startStatus.textContent = `Could not start: ${error.message}. Check Safari site permissions and use HTTPS, then tap to retry.`;
      if (overlay) overlay.style.display = "flex";
    }
  }

  window.handleStart = start;
  startButton?.addEventListener("click", start);
  startButton?.addEventListener("touchend", (event) => { event.preventDefault(); start(); }, { passive: false });
  overlay?.addEventListener("click", (event) => {
    if (event.target === overlay) start();
  });
  $("character-container")?.addEventListener("pointerup", (event) => {
    event.preventDefault();
    window.Sprout?.poke();
  });

  async function startMicrophone() {
    if (!audioContext.audioWorklet || !window.AudioWorkletNode) {
      throw new Error("This browser does not support the phone audio capture worklet");
    }
    await audioContext.audioWorklet.addModule("/phone/audio-worklet.js");
    const source = audioContext.createMediaStreamSource(stream);
    audioNode = new AudioWorkletNode(audioContext, "sprout-pcm-capture", {
      processorOptions: { targetRate: 16000, chunkSamples: 1280 },
    });
    const muteOutput = audioContext.createGain();
    muteOutput.gain.value = 0;
    audioNode.port.onmessage = ({ data }) => {
      if (speaking || socket?.readyState !== WebSocket.OPEN || !(data instanceof ArrayBuffer)) return;
      const packet = new Uint8Array(data.byteLength + 1);
      packet[0] = 0x02;
      packet.set(new Uint8Array(data), 1);
      socket.send(packet.buffer);
    };
    source.connect(audioNode);
    audioNode.connect(muteOutput);
    muteOutput.connect(audioContext.destination);
  }

  function startCamera() {
    clearInterval(cameraTimer);
    let sending = false;
    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d", { alpha: false });
    cameraTimer = setInterval(() => {
      if (sending || socket?.readyState !== WebSocket.OPEN || video.readyState < 2 || !video.videoWidth) return;
      if (socket.bufferedAmount > 2_000_000) return;
      sending = true;
      const rotateToPortrait = video.videoWidth > video.videoHeight;
      canvas.width = rotateToPortrait ? video.videoHeight : video.videoWidth;
      canvas.height = rotateToPortrait ? video.videoWidth : video.videoHeight;
      if (rotateToPortrait) {
        context.save();
        context.translate(canvas.width, 0);
        context.rotate(Math.PI / 2);
        context.drawImage(video, 0, 0, canvas.height, canvas.width);
        context.restore();
      } else {
        context.drawImage(video, 0, 0, canvas.width, canvas.height);
      }
      canvas.toBlob(async (blob) => {
        try {
          if (!blob || socket?.readyState !== WebSocket.OPEN) return;
          const jpeg = await blob.arrayBuffer();
          const packet = new Uint8Array(jpeg.byteLength + 1);
          packet[0] = 0x01;
          packet.set(new Uint8Array(jpeg), 1);
          socket.send(packet.buffer);
        } catch (error) { console.warn("Camera frame send failed", error); }
        finally { sending = false; }
      }, "image/jpeg", 0.82);
    }, 200);
  }

  async function handleSpeak(message) {
    const id = message.id || `speech_${Date.now()}`;
    if (caption) {
      caption.textContent = message.text || "";
      caption.classList.add("visible");
    }
    setEmotion(message.emotion || "speaking", message.intensity ?? 0.8);
    window.Sprout?.setSpeaking(true, { intensity: message.intensity ?? 0.8 });
    speaking = true;
    sendJson({ type: "audio_started", id });
    try {
      if (message.audio_url && audioContext) {
        const response = await fetch(message.audio_url);
        if (!response.ok) throw new Error(`Speech audio request failed (${response.status})`);
        const decoded = await audioContext.decodeAudioData(await response.arrayBuffer());
        const source = audioContext.createBufferSource();
        source.buffer = decoded;
        window.Sprout?.attachAudioSource(source, audioContext);
        source.connect(audioContext.destination);
        await new Promise((resolve) => {
          source.onended = resolve;
          source.start();
        });
        window.Sprout?.detachAudioSource();
      } else {
        await new Promise((resolve) => setTimeout(resolve, Math.max(500, (message.duration || 2) * 1000)));
      }
    } catch (error) {
      console.error("Phone speech playback failed", error);
    } finally {
      speaking = false;
      window.Sprout?.setSpeaking(false);
      sendJson({ type: "audio_ended", id });
      clearTimeout(captionTimer);
      captionTimer = setTimeout(() => caption?.classList.remove("visible"), 1800);
    }
  }

  function handleServerMessage(message) {
    if (!message || typeof message.type !== "string") return;
    switch (message.type) {
      case "pong":
      case "config":
        break;
      case "listening":
        if (listening) listening.style.display = message.active ? "flex" : "none";
        if (message.active) setEmotion("listening", 0.8);
        break;
      case "speak":
        handleSpeak(message);
        break;
      case "emotion":
      case "speech_start":
      case "speech_end":
      case "look":
      case "parameters":
      case "action":
        window.Sprout?.handleServerMessage(message);
        if (message.type === "speech_start" && message.text && caption) {
          caption.textContent = message.text;
          caption.classList.add("visible");
        }
        if (message.type === "speech_end") {
          clearTimeout(captionTimer);
          captionTimer = setTimeout(() => caption?.classList.remove("visible"), 1800);
        }
        break;
      default:
        console.debug("Ignoring phone message", message.type);
    }
  }

  window.addEventListener("beforeunload", () => {
    clearInterval(cameraTimer);
    clearInterval(pingTimer);
    stream?.getTracks().forEach((track) => track.stop());
    socket?.close();
  });
})();

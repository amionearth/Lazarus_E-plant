// SPROUT Unified Mission Command JavaScript Engine

const $ = (id) => document.getElementById(id);
let ws = null;
let simCanvas = null;
let simCtx = null;
let telemetry = {};
let simState = null;
let isDraggingSun = false;
let currentTab = "mission";

// Initialize Dashboard
window.addEventListener("DOMContentLoaded", () => {
  initTabs();
  initWebSocket();
  initDpadControls();
  initSimCanvas();
  initEmotionsGrid();
  startCameraPolling();
  startMetricsPolling();
  loadLogs();
});

// Tab Switching
function initTabs() {
  const tabs = document.querySelectorAll(".tab-btn");
  tabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      tabs.forEach((t) => t.classList.remove("active"));
      document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
      btn.classList.add("active");
      const targetId = `tab-${btn.dataset.tab}`;
      const targetEl = $(targetId);
      if (targetEl) targetEl.classList.add("active");
      currentTab = btn.dataset.tab;
      if (currentTab === "rover" && simCanvas) drawSimCanvas();
    });
  });
}

// WebSocket Connection
function initWebSocket() {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = `${protocol}//${window.location.host}/ws/dashboard`;

  ws = new WebSocket(wsUrl);

  ws.onopen = () => {
    console.log("WebSocket connected to SPROUT server.");
    $("rover-dot").className = "dot active";
  };

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      if (data.type === "telemetry_tick") {
        updateLiveTelemetry(data);
      }
    } catch (e) {
      console.error("Error parsing WS packet:", e);
    }
  };

  ws.onclose = () => {
    $("rover-dot").className = "dot danger";
    setTimeout(initWebSocket, 2000);
  };
}

// Live Telemetry UI Updates
function updateLiveTelemetry(data) {
  telemetry = data;

  // Header Status
  $("top-state-pill").textContent = data.state;
  $("top-emotion-pill").textContent = data.emotion;
  $("top-action-pill").textContent = `ACT: ${data.motor_action}`;
  
  const armBtn = $("btn-arm-toggle");
  if (data.is_armed) {
    armBtn.textContent = "DISARM ROVER";
    armBtn.className = "btn-arm armed";
  } else {
    armBtn.textContent = "ARM MOTORS";
    armBtn.className = "btn-arm";
  }

  // Mission Tab
  $("mission-state").textContent = data.state;
  $("mission-emotion").textContent = data.emotion;
  $("mission-reason").textContent = data.reason;
  $("mission-action").textContent = data.motor_action;
  $("mission-sun-dwell").textContent = `${data.sun_dwell_remaining}s`;
  $("mission-sun-status").textContent = data.sun_satisfied ? "SATISFIED" : "SEEKING";
  $("mission-lonely").textContent = `${data.loneliness_s}s`;
  $("mission-dist").textContent = `${data.distance_cm.toFixed(1)} cm`;
  $("mission-moist").textContent = `${data.moisture_pct}% (${data.moisture_raw})`;

  // Rover Tab
  $("rover-dist-val").textContent = `${data.distance_cm.toFixed(1)} cm`;
  $("rover-moist-pct").textContent = `${data.moisture_pct}%`;
  $("rover-moist-raw").textContent = data.moisture_raw;
  $("rover-light-lvl").textContent = data.light_level.toFixed(2);
  $("rover-light-err").textContent = data.light_error.toFixed(2);

  // Phone metrics
  $("phone-connected-count").textContent = data.connected_phones;
  $("phone-fps-val").textContent = `${data.fps} fps`;
  $("phone-dropped-val").textContent = data.dropped_frames;
  const permissions = data.phone_permissions || {};
  const cameraStatus = $("phone-camera-status");
  const micStatus = $("phone-mic-status");
  const micLevel = $("phone-mic-level");
  if (cameraStatus) {
    cameraStatus.textContent = permissions.camera
      ? `Streaming ${permissions.width || "?"} × ${permissions.height || "?"}`
      : (permissions.error || (data.connected_phones ? "Grant camera permission on phone" : "Waiting for phone"));
  }
  if (micStatus) {
    const mic = data.mic_metrics || {};
    micStatus.textContent = permissions.mic && mic.streaming ? "Streaming" : (permissions.mic ? "Permission granted; waiting for audio" : "Grant microphone permission on phone");
    micLevel.textContent = mic.chunks ? `${mic.chunks} chunks · peak ${mic.peak}/32767 · ${mic.age_seconds}s ago` : "No audio frames received";
  }

  // Simulation Arena
  if (data.sim) {
    simState = data.sim;
    if (currentTab === "rover") drawSimCanvas();
  }
}

// D-Pad and Keyboard Movement Controls
function initDpadControls() {
  const sendMove = (dir) => {
    fetch("/api/rover/move", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dir }),
    });
  };

  const bindBtn = (id, dir) => {
    const el = $(id);
    if (!el) return;
    const start = (e) => { e.preventDefault(); el.classList.add("pressed"); sendMove(dir); };
    const stop = (e) => { e.preventDefault(); el.classList.remove("pressed"); sendMove("S"); };
    el.addEventListener("mousedown", start);
    el.addEventListener("mouseup", stop);
    el.addEventListener("touchstart", start);
    el.addEventListener("touchend", stop);
  };

  bindBtn("dpad-up", "F");
  bindBtn("dpad-down", "B");
  bindBtn("dpad-left", "L");
  bindBtn("dpad-right", "R");
  bindBtn("dpad-stop", "S");

  // Keyboard Hotkeys: W, A, S, D, Space
  window.addEventListener("keydown", (e) => {
    if (["input", "textarea"].includes(document.activeElement.tagName.toLowerCase())) return;
    const key = e.key.toLowerCase();
    if (key === "w") sendMove("F");
    else if (key === "s") sendMove("B");
    else if (key === "a") sendMove("L");
    else if (key === "d") sendMove("R");
    else if (key === " ") {
      e.preventDefault();
      triggerEstop();
    }
  });

  window.addEventListener("keyup", (e) => {
    if (["input", "textarea"].includes(document.activeElement.tagName.toLowerCase())) return;
    const key = e.key.toLowerCase();
    if (["w", "s", "a", "d"].includes(key)) sendMove("S");
  });
}

// Emergency Stop
function triggerEstop() {
  fetch("/api/rover/estop", { method: "POST" })
    .then((r) => r.json())
    .then((d) => console.log("E-STOP triggered:", d));
}

function resetEstop() {
  fetch("/api/rover/reset-estop", { method: "POST" })
    .then((r) => r.json())
    .then((d) => console.log("E-STOP reset:", d));
}

function toggleArm() {
  const isArmed = telemetry.is_armed;
  const endpoint = isArmed ? "/api/rover/disarm" : "/api/rover/arm";
  fetch(endpoint, { method: "POST" });
}

// Speed slider
function updateSpeed(val) {
  $("val-rover-speed").textContent = val;
  fetch("/api/rover/speed", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ speed: parseInt(val, 10) }),
  });
}

// 2D Simulation Canvas
function initSimCanvas() {
  simCanvas = $("sim-canvas");
  if (!simCanvas) return;
  simCtx = simCanvas.getContext("2d");

  // Mouse drag sun lamp
  simCanvas.addEventListener("mousedown", (e) => {
    const rect = simCanvas.getBoundingClientRect();
    const mx = (e.clientX - rect.left) * (simCanvas.width / rect.width);
    const my = (e.clientY - rect.top) * (simCanvas.height / rect.height);
    if (simState) {
      const dist = Math.hypot(mx - simState.sun_x, my - simState.sun_y);
      if (dist < 25) isDraggingSun = true;
    }
  });

  window.addEventListener("mousemove", (e) => {
    if (!isDraggingSun || !simState) return;
    const rect = simCanvas.getBoundingClientRect();
    const mx = Math.max(10, Math.min(simCanvas.width - 10, (e.clientX - rect.left) * (simCanvas.width / rect.width)));
    const my = Math.max(10, Math.min(simCanvas.height - 10, (e.clientY - rect.top) * (simCanvas.height / rect.height)));
    simState.sun_x = mx;
    simState.sun_y = my;
    drawSimCanvas();
  });

  window.addEventListener("mouseup", () => {
    if (isDraggingSun && simState) {
      isDraggingSun = false;
      fetch("/api/rover/sim/sun", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ x: simState.sun_x, y: simState.sun_y, enabled: true }),
      });
    }
  });
}

function drawSimCanvas() {
  if (!simCtx || !simState) return;
  const ctx = simCtx;
  const w = simCanvas.width;
  const h = simCanvas.height;

  // Clear arena
  ctx.fillStyle = "#0c130f";
  ctx.fillRect(0, 0, w, h);

  // Grid
  ctx.strokeStyle = "#1a281f";
  ctx.lineWidth = 1;
  for (let x = 0; x < w; x += 50) {
    ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, h); ctx.stroke();
  }
  for (let y = 0; y < h; y += 50) {
    ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(w, y); ctx.stroke();
  }

  // Draw Obstacles
  ctx.fillStyle = "#263529";
  ctx.strokeStyle = "#384f3e";
  if (simState.obstacles) {
    for (const [ox, oy, rad] of simState.obstacles) {
      ctx.beginPath();
      ctx.arc(ox, oy, rad, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }

  // Draw Sun Lamp
  if (simState.sun_enabled) {
    ctx.fillStyle = "#fcd34d";
    ctx.shadowColor = "#fcd34d";
    ctx.shadowBlur = 15;
    ctx.beginPath();
    ctx.arc(simState.sun_x, simState.sun_y, 14, 0, Math.PI * 2);
    ctx.fill();
    ctx.shadowBlur = 0;
    ctx.fillStyle = "#000";
    ctx.font = "10px monospace";
    ctx.fillText("SUN", simState.sun_x - 10, simState.sun_y + 4);
  }

  // Draw Rover
  const rx = simState.x;
  const ry = simState.y;
  const headingRad = (simState.heading * Math.PI) / 180.0;

  // Sonar beam
  ctx.strokeStyle = "rgba(155, 230, 169, 0.4)";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(rx, ry);
  const sonarDist = telemetry.distance_cm || 60;
  ctx.lineTo(rx + Math.cos(headingRad) * sonarDist, ry + Math.sin(headingRad) * sonarDist);
  ctx.stroke();

  // Rover Body
  ctx.save();
  ctx.translate(rx, ry);
  ctx.rotate(headingRad);
  ctx.fillStyle = "#4fbc77";
  ctx.strokeStyle = "#9be6a9";
  ctx.lineWidth = 2;
  ctx.fillRect(-14, -10, 28, 20);
  ctx.strokeRect(-14, -10, 28, 20);

  // Wheels
  ctx.fillStyle = "#1e2922";
  ctx.fillRect(-12, -13, 8, 4);
  ctx.fillRect(4, -13, 8, 4);
  ctx.fillRect(-12, 9, 8, 4);
  ctx.fillRect(4, 9, 8, 4);

  // Front Heading Indicator
  ctx.fillStyle = "#ff8585";
  ctx.beginPath();
  ctx.arc(12, 0, 3, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

// 25 Canonical Emotions Buttons Grid
function initEmotionsGrid() {
  const emotions = [
    "happy", "sad", "excited", "scared", "angry",
    "surprised", "sleepy", "proud", "playful", "loving",
    "curious", "shy", "embarrassed", "jealous", "disgusted",
    "neutral", "blinking", "speaking", "listening", "thinking",
    "confused", "bored", "winking", "dying", "begging"
  ];

  const grid = $("emotions-grid");
  if (!grid) return;
  grid.innerHTML = "";

  emotions.forEach((emo) => {
    const btn = document.createElement("button");
    btn.className = "emotion-btn";
    btn.textContent = emo;
    btn.onclick = () => {
      fetch("/api/face/emotion", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ emotion: emo, duration: 1.0 }),
      });
    };
    grid.appendChild(btn);
  });
}

// Speak text via API
function sendSpeech() {
  const text = $("speech-input").value.trim();
  const emotion = $("speech-emotion").value;
  if (!text) return;
  fetch("/api/voice/speak", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text, emotion, category: "conversation" }),
  }).then(() => {
    $("speech-input").value = "";
  });
}

// Behavior mode updates
function setBehaviorMode(env_mode, water_mode) {
  fetch("/api/behavior/mode", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ env_mode, water_mode }),
  });
}

function triggerBehaviorAction(action) {
  fetch("/api/behavior/trigger", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
}

// Moisture Calibration Wizard
function calibrateMoisture(type) {
  const raw = telemetry.moisture_raw || 2000;
  const payload = type === "dry" ? { dry_raw: raw } : { wet_raw: raw };
  fetch("/api/rover/calibrate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).then((r) => r.json()).then((d) => {
    alert(`Calibrated ${type.toUpperCase()}: Dry=${d.dry_raw}, Wet=${d.wet_raw}`);
  });
}

// Camera Frame Polling
function startCameraPolling() {
  const camImg = $("cam-preview");
  if (!camImg) return;
  setInterval(() => {
    if (currentTab === "vision") {
      camImg.src = `/api/camera/frame?t=${Date.now()}`;
    }
  }, 400);
}

// Metrics & Stats Polling
function startMetricsPolling() {
  setInterval(() => {
    fetch("/api/system/stats")
      .then((r) => r.json())
      .then((data) => {
        $("sys-cpu").textContent = `${data.cpu_percent}%`;
        $("sys-ram").textContent = `${data.ram_used_mb} MB`;
        $("sys-uptime").textContent = `${data.uptime_seconds}s`;
      })
      .catch(() => {});
  }, 2000);
}

// Load logs
function loadLogs() {
  const container = $("log-stream");
  if (!container) return;
  fetch("/api/logs?limit=50")
    .then((r) => r.json())
    .then((data) => {
      container.innerHTML = data.logs
        .map((l) => `<div class="log-entry ${l.level}"><b>${l.time} [${l.level}]</b> ${l.name}: ${l.message}</div>`)
        .join("");
      container.scrollTop = container.scrollHeight;
    })
    .catch(() => {});
  setTimeout(loadLogs, 3000);
}

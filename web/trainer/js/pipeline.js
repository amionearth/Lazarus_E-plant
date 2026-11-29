// Pipeline Lab module (Full Voice Pipeline End-to-End)
window.PipelineLab = (function() {
  let isRunning = false;
  let pipelineStartTime = 0;
  let lastWakeLatency = 0;
  let lastSttLatency = 0;
  let lastTtsLatency = 0;

  const STAGE_NODES = {
    'IDLE': [],
    'LISTENING': ['nodeMic', 'nodeWake'],
    'WAKE_DETECTED': ['nodeMic', 'nodeWake'],
    'RECORDING': ['nodeMic', 'nodeRec'],
    'TRANSCRIBING': ['nodeStt'],
    'SYNTHESIZING': ['nodeTts'],
    'PLAYING': ['nodePlay'],
    'COOLDOWN': ['nodeCooldown']
  };

  function init() {
    const btnStart = document.getElementById('btnPipeStart');
    const btnStop = document.getElementById('btnPipeStop');

    if (btnStart) {
      btnStart.onclick = async () => {
        const devIdx = document.getElementById('selMicDevice').value;
        const url = devIdx !== "" ? `/api/pipeline/start?device_index=${devIdx}` : '/api/pipeline/start';
        btnStart.disabled = true;
        btnStart.textContent = 'Starting Pipeline...';
        try {
          const res = await fetch(url, { method: 'POST' });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Failed to start pipeline');
          isRunning = true;
          setPipelineRunning(true);
        } catch (err) {
          alert(`Pipeline error: ${err.message}`);
          setPipelineRunning(false);
        } finally {
          btnStart.disabled = false;
          btnStart.textContent = 'Start Continuous Pipeline';
        }
      };
    }

    if (btnStop) {
      btnStop.onclick = async () => {
        await fetch('/api/pipeline/stop', { method: 'POST' });
        isRunning = false;
        setPipelineRunning(false);
        updateStage('IDLE', 'Pipeline stopped by user.');
      };
    }
  }

  function setPipelineRunning(active) {
    isRunning = active;
    const badge = document.getElementById('pipeStatusBadge');
    const overviewBadge = document.getElementById('overviewPipelineStatus');
    if (badge) {
      badge.className = active ? 'pill pill-emerald' : 'pill pill-cyan';
      badge.textContent = active ? 'PIPELINE ACTIVE' : 'IDLE';
    }
    if (overviewBadge) {
      overviewBadge.className = active ? 'pill pill-emerald' : 'pill pill-cyan';
      overviewBadge.textContent = active ? 'PIPELINE RUNNING' : 'PIPELINE IDLE';
    }
  }

  function updateStage(stage, message) {
    const msgEl = document.getElementById('pipeCurrentMessage');
    if (msgEl && message) msgEl.textContent = message;

    // Reset node classes
    const allNodes = ['nodeMic', 'nodeWake', 'nodeRec', 'nodeStt', 'nodeTts', 'nodePlay', 'nodeCooldown'];
    allNodes.forEach(id => {
      const el = document.getElementById(id);
      if (el) el.classList.remove('active', 'success');
    });

    const activeNodes = STAGE_NODES[stage] || [];
    activeNodes.forEach(id => {
      const el = document.getElementById(id);
      if (el) el.classList.add('active');
    });

    if (stage === 'WAKE_DETECTED') {
      pipelineStartTime = performance.now();
    }
  }

  function handleWakeDetected(data) {
    lastWakeLatency = data.latency_ms || 0;
    const el = document.getElementById('pipeLatencyWake');
    if (el) el.textContent = `${lastWakeLatency.toFixed(1)} ms`;
    pipelineStartTime = performance.now();
  }

  function handleSttResult(data) {
    lastSttLatency = data.latency_s || 0;
    const pre = document.getElementById('prePipeSttResult');
    if (pre) pre.textContent = `"${data.text}"`;
    const el = document.getElementById('pipeLatencyStt');
    if (el) el.textContent = `${lastSttLatency.toFixed(2)} s`;
  }

  function handleTtsResult(data) {
    lastTtsLatency = data.latency_s || 0;
    const player = document.getElementById('pipeAudioPlayer');
    if (player && data.audio_url) {
      player.src = data.audio_url;
      // Do NOT call player.play() here to avoid duplicate audio playback echo with backend sounddevice
    }
    const preResponse = document.getElementById('prePipeTtsResponse');
    if (preResponse && data.text) {
      preResponse.textContent = `"${data.text}"`;
    }
    const el = document.getElementById('pipeLatencyTts');
    if (el) el.textContent = `${lastTtsLatency.toFixed(2)} s`;

    if (pipelineStartTime > 0) {
      const totalS = (performance.now() - pipelineStartTime) / 1000.0;
      const totalEl = document.getElementById('pipeLatencyTotal');
      if (totalEl) totalEl.textContent = `${totalS.toFixed(2)} s`;
    }
  }

  return { init, setPipelineRunning, updateStage, handleWakeDetected, handleSttResult, handleTtsResult };
})();

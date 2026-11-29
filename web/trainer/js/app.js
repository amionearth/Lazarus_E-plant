// Main Application Controller
(function() {
  let ws = null;
  let wsReconnectTimer = null;

  function initTabs() {
    const navButtons = document.querySelectorAll('nav button');
    const tabs = document.querySelectorAll('.tab');
    const pageTitle = document.getElementById('pageTitle');
    const headerSub = document.getElementById('headerSub');

    const TITLES = {
      overview: { title: 'Overview', sub: 'Local AI Speech & Wake-Word Testing Workbench' },
      wakeword: { title: 'Wake Word Lab', sub: 'openWakeWord (KIWI) & Picovoice Porcupine + Silero VAD' },
      stt: { title: 'Speech-to-Text Lab', sub: 'Cactus Compute Whistle Offline STT' },
      tts: { title: 'Text-to-Speech Lab', sub: 'Local TTS Comparison: Piper, Kokoro, TinyVoca' },
      pipeline: { title: 'Pipeline Integration Lab', sub: 'Full Wake-Word to Speech Echo Loop' },
      benchmarks: { title: 'Performance Benchmarks', sub: 'Model Latency & Real-Time Factor (SQLite Persisted)' },
      terminal: { title: 'Live Event Terminal', sub: 'Real Backend Event Stream' }
    };

    navButtons.forEach(btn => {
      btn.onclick = () => {
        const tabId = btn.dataset.tab;
        navButtons.forEach(b => b.classList.remove('active'));
        tabs.forEach(t => t.classList.remove('active'));

        btn.classList.add('active');
        const activeTab = document.getElementById(`tab-${tabId}`);
        if (activeTab) activeTab.classList.add('active');

        if (TITLES[tabId]) {
          if (pageTitle) pageTitle.textContent = TITLES[tabId].title;
          if (headerSub) headerSub.textContent = TITLES[tabId].sub;
        }

        // Refresh tab-specific data on view
        if (tabId === 'benchmarks' && window.Charts) window.Charts.loadBenchmarks();
        if (tabId === 'stt' && window.SttLab) window.SttLab.loadHistory();
        if (tabId === 'tts' && window.TtsLab) window.TtsLab.loadStatus();
      };
    });
  }

  function initWebSocket() {
    const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${location.host}/ws`;
    const sysDot = document.getElementById('systemDot');
    const sysStatus = document.getElementById('systemStatus');

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      clearTimeout(wsReconnectTimer);
      if (sysDot) sysDot.classList.add('online');
      if (sysStatus) sysStatus.textContent = 'Local Backend Online';
      if (window.Terminal) {
        window.Terminal.addLog({
          time: new Date().toLocaleTimeString(),
          component: 'SYSTEM',
          message: 'WebSocket connection established with local server.'
        });
      }
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        handleWsMessage(msg);
      } catch (e) {}
    };

    ws.onclose = () => {
      if (sysDot) sysDot.classList.remove('online');
      if (sysStatus) sysStatus.textContent = 'Backend Reconnecting...';
      wsReconnectTimer = setTimeout(initWebSocket, 2000);
    };

    ws.onerror = () => {
      if (ws) ws.close();
    };
  }

  function handleWsMessage(msg) {
    switch (msg.type) {
      case 'log':
        if (window.Terminal) window.Terminal.addLog(msg.item);
        break;

      case 'telemetry':
        if (window.Dashboard) window.Dashboard.updateMetrics(msg.metrics);
        break;

      case 'device_changed':
        if (window.Dashboard) {
          window.Dashboard.syncMicDropdowns(msg.device_index);
          window.Dashboard.refreshDevices();
        }
        break;

      case 'vad':
        if (window.WakeWordLab) window.WakeWordLab.handleVadUpdate(msg);
        break;

      case 'wake_score':
        if (window.WakeWordLab) window.WakeWordLab.handleWakeScoreUpdate(msg);
        break;

      case 'wake_detected':
        if (window.WakeWordLab) window.WakeWordLab.handleWakeDetected(msg);
        if (window.Dashboard) window.Dashboard.handleDetection(msg);
        if (window.PipelineLab) window.PipelineLab.handleWakeDetected(msg);
        break;

      case 'recording_status':
        if (msg.recording && window.SttLab) {
          window.SttLab.setAudioSource(msg.recording.filepath, msg.recording.id);
        }
        break;

      case 'stt_result':
        if (window.PipelineLab) window.PipelineLab.handleSttResult(msg);
        if (window.SttLab) {
          window.SttLab.showResult({ text: msg.text, seconds: msg.latency_s, file: msg.audio_file });
          window.SttLab.loadHistory();
        }
        if (window.Dashboard) window.Dashboard.loadRecentTables();
        break;

      case 'tts_result':
        if (window.PipelineLab) window.PipelineLab.handleTtsResult(msg);
        break;

      case 'pipeline_status':
        if (window.PipelineLab) window.PipelineLab.updateStage(msg.stage, msg.message);
        break;
    }
  }

  function initEmergencyStop() {
    const btnEmergency = document.getElementById('btnEmergencyStop');
    if (btnEmergency) {
      btnEmergency.onclick = async () => {
        try {
          await fetch('/api/emergency_stop', { method: 'POST' });
          if (window.PipelineLab) {
            window.PipelineLab.setPipelineRunning(false);
            window.PipelineLab.updateStage('IDLE', 'Emergency stop triggered.');
          }
          if (window.WakeWordLab) {
            window.WakeWordLab.setListeningState(false);
          }
          alert('EMERGENCY STOP TRIGGERED: Microphone streams, audio recordings, and playback immediately halted.');
        } catch (err) {
          alert(`Emergency stop failed: ${err.message}`);
        }
      };
    }
  }

  function initMicPermissions() {
    const badge = document.getElementById('browserMicBadge');
    const dot = document.getElementById('browserMicDot');
    const statusText = document.getElementById('browserMicStatus');
    const banner = document.getElementById('micPermissionAlert');
    const btnRequest = document.getElementById('btnRequestMicPermission');

    const requestAccess = async () => {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        if (statusText) statusText.textContent = 'MediaDevices Unsupported';
        if (dot) dot.style.background = 'var(--rose)';
        return;
      }
      try {
        if (statusText) statusText.textContent = 'Requesting Mic...';
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (dot) {
          dot.classList.add('online');
          dot.style.background = 'var(--emerald)';
        }
        if (statusText) statusText.textContent = 'Browser Mic: Allowed';
        if (banner) banner.style.display = 'none';

        stream.getTracks().forEach(track => track.stop());
        if (window.Terminal) {
          window.Terminal.addLog({
            time: new Date().toLocaleTimeString(),
            component: 'MIC',
            message: 'Browser microphone access granted.'
          });
        }
      } catch (err) {
        if (dot) {
          dot.classList.remove('online');
          dot.style.background = 'var(--rose)';
        }
        if (statusText) statusText.textContent = 'Browser Mic: Blocked';
        if (banner) banner.style.display = 'flex';
        alert(
          "Microphone Permission Blocked:\n\n" +
          "1. Click the lock or microphone icon in your browser address bar and select 'Allow'.\n" +
          "2. In Windows 11: Go to Settings -> Privacy & security -> Microphone.\n" +
          "   - Ensure 'Microphone access' is ON.\n" +
          "   - Ensure 'Let desktop apps access your microphone' is ON."
        );
      }
    };

    if (badge) badge.onclick = requestAccess;
    if (btnRequest) btnRequest.onclick = requestAccess;

    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
      navigator.mediaDevices.getUserMedia({ audio: true })
        .then(stream => {
          if (dot) {
            dot.classList.add('online');
            dot.style.background = 'var(--emerald)';
          }
          if (statusText) statusText.textContent = 'Browser Mic: Allowed';
          if (banner) banner.style.display = 'none';
          stream.getTracks().forEach(track => track.stop());
        })
        .catch(() => {
          if (dot) dot.style.background = 'var(--amber)';
          if (statusText) statusText.textContent = 'Browser Mic: Click to Allow';
          if (banner) banner.style.display = 'flex';
        });
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    initTabs();
    initEmergencyStop();
    initMicPermissions();
    if (window.Terminal) window.Terminal.init();
    if (window.Charts) window.Charts.init();
    if (window.WakeWordLab) window.WakeWordLab.init();
    if (window.SttLab) window.SttLab.init();
    if (window.TtsLab) window.TtsLab.init();
    if (window.PipelineLab) window.PipelineLab.init();
    if (window.Dashboard) window.Dashboard.init();
    initWebSocket();
  });
})();

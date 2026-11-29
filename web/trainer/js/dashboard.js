// Dashboard Overview & Device Manager module
window.Dashboard = (function() {
  function init() {
    const btnQuickStart = document.getElementById('btnOverviewStartPipe');
    const btnQuickStop = document.getElementById('btnOverviewStopPipe');
    const btnQuickRecord = document.getElementById('btnOverviewQuickRecord');
    const globalMic = document.getElementById('globalMicSelect');
    const wakeMic = document.getElementById('selMicDevice');
    const sttMic = document.getElementById('selSttMicDevice');
    const btnRefreshMics = document.getElementById('btnRefreshMics');

    // Handle global microphone change
    if (globalMic) {
      globalMic.onchange = () => handleMicSelection(globalMic.value);
    }

    // Handle wake word tab microphone change
    if (wakeMic) {
      wakeMic.onchange = () => handleMicSelection(wakeMic.value);
    }

    // Handle STT tab microphone change
    if (sttMic) {
      sttMic.onchange = () => handleMicSelection(sttMic.value);
    }

    // Handle refresh audio devices button
    if (btnRefreshMics) {
      btnRefreshMics.onclick = async () => {
        btnRefreshMics.style.transform = 'rotate(180deg)';
        await refreshDevices();
        setTimeout(() => { btnRefreshMics.style.transform = ''; }, 300);
      };
    }

    if (btnQuickStart) {
      btnQuickStart.onclick = async () => {
        const devIdx = globalMic ? globalMic.value : (wakeMic ? wakeMic.value : "");
        const url = devIdx !== "" ? `/api/pipeline/start?device_index=${devIdx}` : '/api/pipeline/start';
        await fetch(url, { method: 'POST' });
        window.PipelineLab.setPipelineRunning(true);
      };
    }

    if (btnQuickStop) {
      btnQuickStop.onclick = async () => {
        await fetch('/api/pipeline/stop', { method: 'POST' });
        window.PipelineLab.setPipelineRunning(false);
      };
    }

    if (btnQuickRecord) {
      btnQuickRecord.onclick = () => {
        const sttBtn = document.querySelector('nav button[data-tab="stt"]');
        if (sttBtn) sttBtn.click();
        const recordBtn = document.getElementById('btnSttRecordToggle');
        if (recordBtn) recordBtn.click();
      };
    }

    loadInitialData();
  }

  async function handleMicSelection(devVal) {
    const device_index = devVal !== "" ? parseInt(devVal) : null;
    try {
      const res = await fetch('/api/mic/select', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ device_index })
      });
      const data = await res.json();
      syncMicDropdowns(device_index);
      updateMicCard(data.device_name || 'Selected Device', device_index);
    } catch (err) {
      alert(`Could not switch microphone: ${err.message}`);
    }
  }

  async function refreshDevices() {
    try {
      const res = await fetch('/api/devices');
      const data = await res.json();
      updateDevices(data.input_devices || [], data.selected_device);
    } catch (e) {}
  }

  async function loadInitialData() {
    try {
      const res = await fetch('/api/status');
      const data = await res.json();
      const selected = data.state ? data.state.selected_device : null;
      updateDevices(data.input_devices || [], selected);
      updateState(data.state);
      updateMetrics(data.metrics);
      loadRecentTables();
    } catch (e) {}
  }

  function updateDevices(devices, selectedDevice) {
    const globalMic = document.getElementById('globalMicSelect');
    const wakeMic = document.getElementById('selMicDevice');
    const sttMic = document.getElementById('selSttMicDevice');
    const dropdowns = [globalMic, wakeMic, sttMic].filter(Boolean);

    dropdowns.forEach(sel => {
      sel.innerHTML = '<option value="">Default System Microphone</option>';
      devices.forEach(d => {
        if (d.index >= 0) {
          const opt = document.createElement('option');
          opt.value = d.index;
          const star = d.is_recommended ? ' ⭐ [Recommended]' : '';
          opt.textContent = `${d.display_name || d.name}${star}`;
          sel.appendChild(opt);
        }
      });
      if (selectedDevice !== undefined && selectedDevice !== null) {
        sel.value = selectedDevice;
      } else {
        sel.value = "";
      }
    });

    // Update Overview Card
    let activeName = "Default System Microphone";
    if (selectedDevice !== undefined && selectedDevice !== null) {
      const match = devices.find(d => d.index === selectedDevice);
      if (match) activeName = match.display_name || match.name;
    } else {
      const def = devices.find(d => d.is_default);
      if (def) activeName = def.display_name || def.name;
    }
    updateMicCard(activeName, selectedDevice);
  }

  function syncMicDropdowns(devIdx) {
    const globalMic = document.getElementById('globalMicSelect');
    const wakeMic = document.getElementById('selMicDevice');
    const sttMic = document.getElementById('selSttMicDevice');
    const val = (devIdx !== null && devIdx !== undefined) ? String(devIdx) : "";
    if (globalMic) globalMic.value = val;
    if (wakeMic) wakeMic.value = val;
    if (sttMic) sttMic.value = val;
  }

  function updateMicCard(name, devIdx) {
    const cardMicStatus = document.getElementById('cardMicStatus');
    const cardMicName = document.getElementById('cardMicName');
    if (cardMicStatus) {
      cardMicStatus.textContent = name;
      cardMicStatus.style.fontSize = name.length > 20 ? '16px' : '20px';
    }
    if (cardMicName) {
      cardMicName.textContent = devIdx !== null && devIdx !== undefined ? `Device Index: ${devIdx}` : 'System Default Input';
    }
  }

  function updateState(st) {
    if (!st) return;
    const cardWake = document.getElementById('cardWakeEngine');
    const cardStt = document.getElementById('cardSttEngine');
    const cardTts = document.getElementById('cardTtsEngine');
    const cardDetections = document.getElementById('metricDetections');
    const lastDet = document.getElementById('metricLastDetection');

    if (cardWake) cardWake.textContent = st.active_wakeword_engine || 'openWakeWord';
    if (cardStt) cardStt.textContent = (st.active_stt_engine || 'Whistle').toUpperCase();
    if (cardTts) cardTts.textContent = (st.active_tts_engine || 'Piper').toUpperCase();
    if (cardDetections) cardDetections.textContent = st.detection_count || 0;
    if (lastDet && st.last_detection_timestamp) {
      lastDet.textContent = `Last: ${st.last_detection_timestamp} (Score: ${st.last_score ? st.last_score.toFixed(2) : '0'})`;
    }
    if (st.selected_device !== undefined) {
      syncMicDropdowns(st.selected_device);
    }
  }

  function updateMetrics(metrics) {
    if (!metrics) return;
    const cpuEl = document.getElementById('metricCpu');
    const procCpuEl = document.getElementById('metricProcessCpu');
    const ramEl = document.getElementById('metricRam');
    const ramPctEl = document.getElementById('metricRamPercent');

    if (cpuEl) cpuEl.textContent = `${metrics.system_cpu_percent}%`;
    if (procCpuEl) procCpuEl.textContent = `Process: ${metrics.process_cpu_percent}%`;
    if (ramEl) ramEl.textContent = `${metrics.ram_mb} MB`;
    if (ramPctEl) ramPctEl.textContent = `System: ${metrics.ram_percent}%`;
  }

  async function loadRecentTables() {
    try {
      const resStt = await fetch('/api/stt/history');
      const sttData = await resStt.json();
      const sttBody = document.getElementById('overviewTranscriptionsBody');
      if (sttBody && sttData.length) {
        sttBody.innerHTML = sttData.slice(0, 5).map(item => `<tr>
          <td style="color:var(--text-dim); font-size:11px;">${item.timestamp ? item.timestamp.substring(11, 19) : '—'}</td>
          <td><strong>${item.text ? item.text.substring(0, 45) : '[empty]'}</strong></td>
          <td>${item.duration_s ? item.duration_s.toFixed(1) : '0'}s</td>
        </tr>`).join('');
      }
    } catch (e) {}
  }

  function handleDetection(data) {
    const cardDetections = document.getElementById('metricDetections');
    const lastDet = document.getElementById('metricLastDetection');
    if (cardDetections) cardDetections.textContent = data.count;
    if (lastDet) lastDet.textContent = `Last: ${data.timestamp} (Score: ${data.score})`;

    const tbody = document.getElementById('overviewDetectionsBody');
    if (tbody) {
      const row = `<tr>
        <td style="color:var(--text-dim); font-size:11px;">${data.timestamp}</td>
        <td><span class="pill pill-cyan">KIWI</span></td>
        <td><strong>${data.score}</strong></td>
        <td>${data.latency_ms.toFixed(1)} ms</td>
      </tr>`;
      if (tbody.innerHTML.includes('No detections yet')) {
        tbody.innerHTML = row;
      } else {
        tbody.innerHTML = row + tbody.innerHTML;
      }
    }
  }

  return { init, updateDevices, updateState, updateMetrics, handleDetection, loadRecentTables, syncMicDropdowns, refreshDevices };
})();

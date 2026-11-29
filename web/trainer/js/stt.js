// STT Lab module (Cactus Compute Whistle STT with Real-Time Laptop & Browser Mic Support)
window.SttLab = (function() {
  let isRecording = false;
  let recordTimer = null;
  let recordSeconds = 0;
  let currentFilepath = null;

  // Browser AudioContext state for true PCM WAV recording
  let audioContext = null;
  let mediaStream = null;
  let scriptProcessor = null;
  let pcmChunks = [];
  let analyser = null;
  let animFrameId = null;

  // Simulated visualizer state for backend recording
  let simAnimId = null;

  function init() {
    const btnRecord = document.getElementById('btnSttRecordToggle');
    const dot = document.getElementById('sttRecordDot');
    const recordText = document.getElementById('sttRecordText');
    const selMode = document.getElementById('selSttRecordMode');

    if (btnRecord) {
      btnRecord.onclick = async () => {
        if (!isRecording) {
          const mode = selMode ? selMode.value : 'backend';
          if (mode === 'browser') {
            await startBrowserPcmRecording(btnRecord, dot, recordText);
          } else {
            await startBackendRecording(btnRecord, dot, recordText);
          }
        } else {
          await stopRecording(btnRecord, dot, recordText);
        }
      };
    }

    const fileUpload = document.getElementById('fileSttUpload');
    if (fileUpload) {
      fileUpload.onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const fd = new FormData();
        fd.append('file', file);
        const badge = document.getElementById('sttLatencyBadge');
        if (badge) badge.textContent = 'Uploading & transcribing...';
        showNotice('');
        try {
          const res = await fetch('/api/stt/transcribe', { method: 'POST', body: fd });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'STT failed');
          if (data.file) setAudioSource(data.file);
          showResult(data);
          loadHistory();
          showNotice(`File "${file.name}" transcribed successfully.`, 'info');
        } catch (err) {
          alert(`STT error: ${err.message}`);
          showNotice(`STT error: ${err.message}`, 'warn');
        } finally {
          if (badge) badge.textContent = 'Processing: Ready';
        }
      };
    }

    const btnTranscribe = document.getElementById('btnExecuteTranscription');
    if (btnTranscribe) {
      btnTranscribe.onclick = async () => {
        if (!currentFilepath) {
          showNotice('Please click "Record From Microphone" first, speak into your mic, then click "Stop" (or upload a WAV file).', 'warn');
          alert('Record from microphone or upload a WAV file first.');
          return;
        }
        await executeTranscription(currentFilepath);
      };
    }

    initWaveformCanvas();
    loadHistory();
  }

  // Pure JavaScript 16-bit Mono PCM WAV Encoder
  function encodeWav(samples, sampleRate) {
    const buffer = new ArrayBuffer(44 + samples.length * 2);
    const view = new DataView(buffer);

    function writeString(view, offset, string) {
      for (let i = 0; i < string.length; i++) {
        view.setUint8(offset + i, string.charCodeAt(i));
      }
    }

    writeString(view, 0, 'RIFF');
    view.setUint32(4, 36 + samples.length * 2, true);
    writeString(view, 8, 'WAVE');
    writeString(view, 12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true); // PCM format
    view.setUint16(22, 1, true); // Mono channel
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true); // 16-bit
    writeString(view, 36, 'data');
    view.setUint32(40, samples.length * 2, true);

    let offset = 44;
    for (let i = 0; i < samples.length; i++, offset += 2) {
      const s = Math.max(-1, Math.min(1, samples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
    }

    return new Blob([buffer], { type: 'audio/wav' });
  }

  // --- Backend Hardware Microphone Recording ---
  async function startBackendRecording(btn, dot, textEl) {
    showNotice('');
    try {
      const devSelect = document.getElementById('selSttMicDevice') || document.getElementById('globalMicSelect') || document.getElementById('selMicDevice');
      const devIdx = devSelect ? devSelect.value : "";
      const url = devIdx !== "" ? `/api/record/start?device_index=${encodeURIComponent(devIdx)}` : '/api/record/start';
      const res = await fetch(url, { method: 'POST' });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Failed to start backend recording');
      }

      isRecording = true;
      btn.classList.remove('btn-primary');
      btn.classList.add('btn-danger');
      if (dot) dot.classList.add('online');
      recordSeconds = 0;
      textEl.textContent = '⏹ Stop Recording (0s)';

      startSimulatedWaveform();

      recordTimer = setInterval(() => {
        recordSeconds++;
        textEl.textContent = `⏹ Stop Recording (${recordSeconds}s)`;
        if (recordSeconds >= 12) {
          stopRecording(btn, dot, textEl);
        }
      }, 1000);
    } catch (err) {
      alert(`Could not start recording: ${err.message}`);
      showNotice(`Error: ${err.message}`, 'warn');
    }
  }

  // --- Browser Web Audio PCM Recording ---
  async function startBrowserPcmRecording(btn, dot, textEl) {
    showNotice('');
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      alert('Browser microphone API not supported in this browser. Please switch Recording Mode to "Laptop Hardware Mic".');
      return;
    }

    try {
      mediaStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: false,
          noiseSuppression: false,
          autoGainControl: true
        }
      });

      audioContext = new (window.AudioContext || window.webkitAudioContext)();
      const actualSampleRate = audioContext.sampleRate;
      const source = audioContext.createMediaStreamSource(mediaStream);
      analyser = audioContext.createAnalyser();
      analyser.fftSize = 128;
      source.connect(analyser);

      // Buffer audio samples using ScriptProcessorNode
      const bufferSize = 4096;
      scriptProcessor = audioContext.createScriptProcessor(bufferSize, 1, 1);
      pcmChunks = [];

      scriptProcessor.onaudioprocess = (e) => {
        if (!isRecording) return;
        const inputData = e.inputBuffer.getChannelData(0);
        pcmChunks.push(new Float32Array(inputData));
      };

      source.connect(scriptProcessor);
      scriptProcessor.connect(audioContext.destination);

      isRecording = true;
      btn.classList.remove('btn-primary');
      btn.classList.add('btn-danger');
      if (dot) dot.classList.add('online');
      recordSeconds = 0;
      textEl.textContent = '⏹ Stop Recording (0s)';

      visualizeLiveAudio(analyser);

      recordTimer = setInterval(() => {
        recordSeconds++;
        textEl.textContent = `⏹ Stop Recording (${recordSeconds}s)`;
        if (recordSeconds >= 12) {
          stopRecording(btn, dot, textEl);
        }
      }, 1000);
    } catch (err) {
      alert(`Browser microphone access failed: ${err.message}\nMake sure microphone permission is granted in your browser.`);
      showNotice(`Microphone access error: ${err.message}`, 'warn');
    }
  }

  // --- Stop Recording & Auto Transcribe ---
  async function stopRecording(btn, dot, textEl) {
    clearInterval(recordTimer);
    stopSimulatedWaveform();
    isRecording = false;
    btn.classList.remove('btn-danger');
    btn.classList.add('btn-primary');
    if (dot) dot.classList.remove('online');
    btn.disabled = true;
    textEl.textContent = 'Saving audio...';

    const selMode = document.getElementById('selSttRecordMode');
    const mode = selMode ? selMode.value : 'backend';

    if (mode === 'browser') {
      await stopBrowserPcmRecording(btn, textEl);
      return;
    }

    // Stop backend hardware recording
    try {
      const res = await fetch('/api/record/stop', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to stop recording');

      if (data.filepath) {
        setAudioSource(data.filepath, data.id);

        if (data.is_silent) {
          showNotice('⚠️ Audio recording was nearly silent. Check if your microphone is unmuted, or switch to "Microphone Array" in the dropdown above.', 'warn');
        } else {
          showNotice(`Captured ${data.duration}s recording (${data.filename}). Transcribing with Whistle...`, 'info');
        }

        // Automatically trigger Whistle STT
        await executeTranscription(data.filepath);
      } else {
        showNotice('No audio data captured. Please check microphone and try again.', 'warn');
      }
    } catch (err) {
      alert(`Failed to save recording: ${err.message}`);
      showNotice(`Error: ${err.message}`, 'warn');
    } finally {
      textEl.textContent = 'Record From Microphone';
      btn.disabled = false;
    }
  }

  async function stopBrowserPcmRecording(btn, textEl) {
    if (animFrameId) cancelAnimationFrame(animFrameId);
    if (scriptProcessor) {
      scriptProcessor.disconnect();
      scriptProcessor = null;
    }
    if (mediaStream) {
      mediaStream.getTracks().forEach(t => t.stop());
      mediaStream = null;
    }

    const totalSamples = pcmChunks.reduce((acc, chunk) => acc + chunk.length, 0);
    if (totalSamples === 0) {
      alert('No audio samples captured from browser microphone.');
      textEl.textContent = 'Record From Microphone';
      btn.disabled = false;
      return;
    }

    const flatSamples = new Float32Array(totalSamples);
    let offset = 0;
    for (const chunk of pcmChunks) {
      flatSamples.set(chunk, offset);
      offset += chunk.length;
    }
    pcmChunks = [];

    const sr = audioContext ? audioContext.sampleRate : 16000;
    if (audioContext && audioContext.state !== 'closed') {
      audioContext.close();
      audioContext = null;
    }

    // Encode to valid 16-bit PCM WAV Blob
    const wavBlob = encodeWav(flatSamples, sr);
    const fd = new FormData();
    fd.append('file', wavBlob, `browser_rec_${Date.now()}.wav`);

    textEl.textContent = 'Transcribing audio...';
    const badge = document.getElementById('sttLatencyBadge');
    if (badge) badge.textContent = 'Uploading & transcribing...';

    try {
      const res = await fetch('/api/stt/transcribe', { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Transcription failed');

      if (data.file) setAudioSource(data.file);
      showResult(data);
      loadHistory();
      showNotice(`Speech recognized: "${data.text || '[empty]'}"`, 'info');
    } catch (err) {
      alert(`Transcription failed: ${err.message}`);
      showNotice(`Transcription failed: ${err.message}`, 'warn');
    } finally {
      textEl.textContent = 'Record From Microphone';
      btn.disabled = false;
      if (badge) badge.textContent = 'Processing: Ready';
    }
  }

  // --- Execute Transcription ---
  async function executeTranscription(filepath) {
    const btnTranscribe = document.getElementById('btnExecuteTranscription');
    const badge = document.getElementById('sttLatencyBadge');
    if (btnTranscribe) {
      btnTranscribe.disabled = true;
      btnTranscribe.textContent = 'Transcribing with Whistle...';
    }
    if (badge) badge.textContent = 'Whistle inference in progress...';

    try {
      const fd = new FormData();
      fd.append('filepath', filepath);
      const res = await fetch('/api/stt/transcribe', { method: 'POST', body: fd });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Transcription failed');

      showResult(data);
      loadHistory();
      if (!data.text) {
        showNotice('Whistle finished transcribing, but no speech was detected in the audio.', 'info');
      } else {
        showNotice(`Recognized text: "${data.text}"`, 'info');
      }
    } catch (err) {
      alert(`Transcription error: ${err.message}`);
      showNotice(`Transcription failed: ${err.message}`, 'warn');
    } finally {
      if (btnTranscribe) {
        btnTranscribe.disabled = false;
        btnTranscribe.textContent = 'Transcribe Audio';
      }
      if (badge) badge.textContent = 'Processing: Ready';
    }
  }

  // --- Visualizers ---
  function visualizeLiveAudio(analyserNode) {
    const canvas = document.getElementById('sttWaveformCanvas');
    if (!canvas || !analyserNode) return;
    const ctx = canvas.getContext('2d');
    const bufferLength = analyserNode.frequencyBinCount;
    const dataArray = new Uint8Array(bufferLength);

    function draw() {
      if (!isRecording) return;
      animFrameId = requestAnimationFrame(draw);
      analyserNode.getByteFrequencyData(dataArray);

      ctx.fillStyle = '#0a0f16';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const barWidth = (canvas.width / bufferLength) * 2.5;
      let x = 0;

      for (let i = 0; i < bufferLength; i++) {
        const barHeight = (dataArray[i] / 255.0) * (canvas.height - 10);
        ctx.fillStyle = '#38bdf8';
        ctx.fillRect(x, canvas.height - barHeight, barWidth, barHeight);
        x += barWidth + 1;
      }
    }
    draw();
  }

  function startSimulatedWaveform() {
    const canvas = document.getElementById('sttWaveformCanvas');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    let tick = 0;

    function draw() {
      if (!isRecording) return;
      simAnimId = requestAnimationFrame(draw);
      tick++;

      ctx.fillStyle = '#0a0f16';
      ctx.fillRect(0, 0, canvas.width, canvas.height);

      const bars = 40;
      const barWidth = canvas.width / bars;
      for (let i = 0; i < bars; i++) {
        const h = Math.abs(Math.sin((i + tick) * 0.2)) * 50 + 10;
        const x = i * barWidth;
        const y = (canvas.height - h) / 2;
        ctx.fillStyle = '#38bdf8';
        ctx.fillRect(x, y, Math.max(1, barWidth - 3), h);
      }
    }
    draw();
  }

  function stopSimulatedWaveform() {
    if (simAnimId) {
      cancelAnimationFrame(simAnimId);
      simAnimId = null;
    }
  }

  function setAudioSource(filepath, recId) {
    currentFilepath = filepath;
    const playerContainer = document.getElementById('sttAudioPlayerContainer');
    const player = document.getElementById('sttAudioPlayer');
    if (playerContainer && player) {
      playerContainer.style.display = 'block';
      player.src = filepath;
      player.load();
    }
    if (recId) {
      fetch(`/api/recordings/${recId}/peaks`).then(r => r.json()).then(d => {
        if (d.peaks) drawWaveform(d.peaks);
      }).catch(() => drawDummyWaveform());
    } else {
      drawDummyWaveform();
    }
  }

  function showResult(data) {
    const pre = document.getElementById('preSttResult');
    if (pre) {
      pre.textContent = data.text ? `"${data.text}"` : '[No speech recognized]';
    }
    const badge = document.getElementById('sttLatencyBadge');
    if (badge) {
      const dur = data.audio_duration !== undefined ? data.audio_duration : 0.0;
      const rtf = data.rtf !== undefined ? data.rtf : 0.0;
      badge.textContent = `Completed in ${data.seconds}s (Audio: ${dur}s, RTF: ${rtf})`;
    }
    if (data.file) {
      setAudioSource(data.file);
    }
  }

  function showNotice(text, type) {
    const box = document.getElementById('sttNoticeBox');
    if (!box) return;
    if (!text) {
      box.style.display = 'none';
      return;
    }
    box.style.display = 'block';
    box.textContent = text;
    if (type === 'warn') {
      box.style.background = 'rgba(245, 158, 11, 0.15)';
      box.style.border = '1px solid var(--amber)';
      box.style.color = 'var(--amber)';
    } else {
      box.style.background = 'rgba(56, 189, 248, 0.12)';
      box.style.border = '1px solid var(--cyan)';
      box.style.color = 'var(--cyan)';
    }
  }

  async function loadHistory() {
    try {
      const res = await fetch('/api/stt/history');
      const data = await res.json();
      renderHistoryTable(data);
    } catch (e) {}
  }

  function renderHistoryTable(data) {
    const tbody = document.getElementById('sttHistoryBody');
    if (!tbody) return;
    if (!data || data.length === 0) {
      tbody.innerHTML = `<tr><td colspan="7" style="text-align:center;color:var(--text-dim)">No history recorded</td></tr>`;
      return;
    }

    tbody.innerHTML = data.map(item => {
      const timeStr = item.timestamp ? item.timestamp.replace('T', ' ').substring(0, 19) : '—';
      const rtf = item.duration_s > 0 ? (item.process_time_s / item.duration_s).toFixed(3) : '—';
      return `<tr>
        <td>#${item.id}</td>
        <td><code>${escapeHtml(item.audio_path.split(/[\\/]/).pop())}</code></td>
        <td><strong>${escapeHtml(item.text || '[empty]')}</strong></td>
        <td>${item.duration_s ? item.duration_s.toFixed(2) : '0.00'}s</td>
        <td>${item.process_time_s ? item.process_time_s.toFixed(3) : '0.000'}s</td>
        <td>${rtf}</td>
        <td style="color:var(--text-dim); font-size:11px;">${timeStr}</td>
      </tr>`;
    }).join('');
  }

  function initWaveformCanvas() {
    const canvas = document.getElementById('sttWaveformCanvas');
    if (!canvas) return;
    canvas.width = canvas.parentElement.clientWidth || 600;
    canvas.height = 80;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#0a0f16';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.strokeStyle = '#1f2b3a';
    ctx.beginPath();
    ctx.moveTo(0, 40);
    ctx.lineTo(canvas.width, 40);
    ctx.stroke();
  }

  function drawWaveform(peaks) {
    const canvas = document.getElementById('sttWaveformCanvas');
    if (!canvas || !peaks || !peaks.length) return;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#0a0f16';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    const barWidth = canvas.width / peaks.length;
    for (let i = 0; i < peaks.length; i++) {
      const h = Math.max(3, peaks[i] * 70);
      const x = i * barWidth;
      const y = (canvas.height - h) / 2;
      ctx.fillStyle = '#38bdf8';
      ctx.fillRect(x, y, Math.max(1, barWidth - 1), h);
    }
  }

  function drawDummyWaveform() {
    const dummy = [];
    for (let i = 0; i < 80; i++) {
      dummy.push(Math.abs(Math.sin(i * 0.15)) * 0.7 + Math.random() * 0.2);
    }
    drawWaveform(dummy);
  }

  function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  return { init, loadHistory, showResult, setAudioSource };
})();
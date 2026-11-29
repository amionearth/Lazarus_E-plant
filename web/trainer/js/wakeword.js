// Wake Word Lab module
window.WakeWordLab = (function() {
  let isListening = false;

  function init() {
    const selEngine = document.getElementById('selWakeEngine');
    const cfgOww = document.getElementById('cfgOpenWakeWord');
    const cfgPorc = document.getElementById('cfgPorcupine');
    const badge = document.getElementById('wakeEngineBadge');

    if (selEngine) {
      selEngine.onchange = () => {
        const val = selEngine.value;
        if (cfgOww) cfgOww.style.display = val === 'openwakeword' ? 'block' : 'none';
        if (cfgPorc) cfgPorc.style.display = val === 'porcupine' ? 'block' : 'none';
        if (badge) badge.textContent = val === 'openwakeword' ? 'openWakeWord (Primary)' : 'Picovoice Porcupine';
      };
    }

    const btnValidate = document.getElementById('btnValidateOwwModel');
    const preValid = document.getElementById('preValidationResult');
    if (btnValidate) {
      btnValidate.onclick = async () => {
        if (preValid) { preValid.style.display = 'block'; preValid.textContent = 'Validating ONNX model session...'; }
        try {
          const res = await fetch('/api/test/model', { method: 'POST' });
          const data = await res.json();
          if (preValid) preValid.textContent = JSON.stringify(data, null, 2);
        } catch (e) {
          if (preValid) preValid.textContent = `Error: ${e.message}`;
        }
      };
    }

    const fileUploadOww = document.getElementById('fileUploadOww');
    if (fileUploadOww) {
      fileUploadOww.onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const fd = new FormData();
        fd.append('file', file);
        if (preValid) { preValid.style.display = 'block'; preValid.textContent = 'Uploading model...'; }
        try {
          const res = await fetch('/api/models/upload', { method: 'POST', body: fd });
          const data = await res.json();
          if (preValid) preValid.textContent = `Uploaded: ${data.path} (${data.size} bytes). Now click Validate.`;
          document.getElementById('inpOwwModelPath').value = data.path;
        } catch (err) {
          if (preValid) preValid.textContent = `Upload failed: ${err.message}`;
        }
      };
    }

    const fileUploadPpn = document.getElementById('fileUploadPpn');
    if (fileUploadPpn) {
      fileUploadPpn.onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const fd = new FormData();
        fd.append('file', file);
        const res = await fetch('/api/models/upload', { method: 'POST', body: fd });
        const data = await res.json();
        document.getElementById('inpPorcupineKeywordPath').value = data.path;
        alert(`Uploaded Porcupine .ppn keyword: ${data.path}`);
      };
    }

    const btnToggle = document.getElementById('btnToggleListening');
    if (btnToggle) {
      btnToggle.onclick = async () => {
        const engine = selEngine ? selEngine.value : 'openwakeword';
        const devIdx = document.getElementById('selMicDevice').value;
        const device_index = devIdx !== "" ? parseInt(devIdx) : null;

        if (!isListening) {
          try {
            btnToggle.textContent = 'Starting...';
            const res = await fetch('/api/wakeword/listen/start', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ engine, device_index })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Failed to start listening');
            isListening = true;
            btnToggle.textContent = 'Stop Continuous Listening';
            btnToggle.className = 'btn btn-danger';
          } catch (err) {
            btnToggle.textContent = 'Start Continuous Listening';
            alert(`Could not start listening: ${err.message}`);
          }
        } else {
          await fetch('/api/wakeword/listen/stop', { method: 'POST' });
          isListening = false;
          btnToggle.textContent = 'Start Continuous Listening';
          btnToggle.className = 'btn btn-emerald';
        }
      };
    }

    const btnSave = document.getElementById('btnSaveWakeSettings');
    if (btnSave) {
      btnSave.onclick = async () => {
        const cfgRes = await fetch('/api/config');
        const cfg = await cfgRes.json();
        cfg.wakeword = cfg.wakeword || {};
        cfg.wakeword.engine = selEngine ? selEngine.value : 'openwakeword';
        cfg.wakeword.model_path = document.getElementById('inpOwwModelPath').value;
        cfg.wakeword.threshold = parseFloat(document.getElementById('inpOwwThreshold').value) || 0.5;
        cfg.wakeword.vad_threshold = parseFloat(document.getElementById('inpVadThreshold').value) || 0.5;
        cfg.wakeword.porcupine_keyword_path = document.getElementById('inpPorcupineKeywordPath').value;
        cfg.wakeword.sensitivity = parseFloat(document.getElementById('inpPorcupineSensitivity').value) || 0.5;

        await fetch('/api/config', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ config: cfg })
        });
        btnSave.textContent = 'Saved!';
        setTimeout(() => { btnSave.textContent = 'Save Settings'; }, 1500);
      };
    }

    // Accuracy Lab
    const btnEval = document.getElementById('btnRunEvaluation');
    if (btnEval) {
      btnEval.onclick = async () => {
        const posFiles = document.getElementById('filePositiveClips').files;
        const negFiles = document.getElementById('fileNegativeClips').files;
        if (!posFiles.length || !negFiles.length) {
          alert('Upload at least one positive KIWI WAV clip and one negative WAV clip.');
          return;
        }

        const fd = new FormData();
        for (let i = 0; i < posFiles.length; i++) fd.append('positive', posFiles[i]);
        for (let i = 0; i < negFiles.length; i++) fd.append('negative', negFiles[i]);
        if (document.getElementById('chkApplyRecommendedThreshold').checked) {
          fd.append('apply_threshold', 'true');
        }

        btnEval.textContent = 'Evaluating & Sweeping...';
        btnEval.disabled = true;
        try {
          const res = await fetch('/api/wakeword/evaluate', { method: 'POST', body: fd });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Evaluation failed');
          renderEvaluationResults(data);
        } catch (err) {
          alert(`Accuracy lab error: ${err.message}`);
        } finally {
          btnEval.textContent = 'Run Accuracy Calibration';
          btnEval.disabled = false;
        }
      };
    }

    // Single clip test
    const fileTestSingle = document.getElementById('fileTestSingleClip');
    if (fileTestSingle) {
      fileTestSingle.onchange = async (e) => {
        const file = e.target.files[0];
        if (!file) return;
        const fd = new FormData();
        fd.append('file', file);
        try {
          const res = await fetch('/api/wakeword/test_clip', { method: 'POST', body: fd });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Clip test failed');
          alert(`Clip Test: ${data.file}\nScore: ${data.score}\nThreshold: ${data.threshold}\nDetected: ${data.detected}`);
        } catch (err) {
          alert(`Test failed: ${err.message}`);
        }
      };
    }

    loadInitialStatus();
    initKiwiTrainer();
  }

  function initKiwiTrainer() {
    const btnRecordPos = document.getElementById('btnRecordKiwiPos');
    const btnRecordNeg = document.getElementById('btnRecordKiwiNeg');
    const btnAutoCal = document.getElementById('btnTrainerAutoCalibrate');
    const btnRefresh = document.getElementById('btnTrainerRefresh');
    const lblStatus = document.getElementById('lblTrainerStatus');

    const record = async (type, dur, promptText) => {
      if (lblStatus) {
        lblStatus.textContent = promptText;
        lblStatus.style.color = 'var(--cyan)';
      }
      if (btnRecordPos) btnRecordPos.disabled = true;
      if (btnRecordNeg) btnRecordNeg.disabled = true;

      // 1. Try Browser MediaRecorder for native permission prompt and direct audio capture
      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const chunks = [];
          const rec = new MediaRecorder(stream);
          rec.ondataavailable = e => { if (e.data.size > 0) chunks.push(e.data); };
          rec.onstop = async () => {
            stream.getTracks().forEach(t => t.stop());
            const blob = new Blob(chunks, { type: 'audio/wav' });
            const fd = new FormData();
            fd.append('file', blob, `kiwi_${type}_${Date.now()}.wav`);
            fd.append('clip_type', type);
            try {
              const res = await fetch('/api/kiwi_trainer/upload_clip', { method: 'POST', body: fd });
              const data = await res.json();
              if (lblStatus) {
                lblStatus.textContent = `Saved ${type} clip: ${data.filename}`;
                lblStatus.style.color = 'var(--emerald)';
              }
              await loadKiwiTrainerStatus();
            } catch (err) {
              if (lblStatus) {
                lblStatus.textContent = `Upload error: ${err.message}`;
                lblStatus.style.color = 'var(--rose)';
              }
            } finally {
              if (btnRecordPos) btnRecordPos.disabled = false;
              if (btnRecordNeg) btnRecordNeg.disabled = false;
            }
          };

          rec.start();
          setTimeout(() => { if (rec.state !== 'inactive') rec.stop(); }, dur * 1000);
          return;
        } catch (permErr) {
          console.warn("Browser mic unavailable, falling back to backend mic:", permErr);
        }
      }

      // 2. Fallback to Backend Sounddevice recording
      try {
        const res = await fetch('/api/kiwi_trainer/record', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ clip_type: type, duration_s: dur })
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail || 'Recording failed');
        if (lblStatus) {
          lblStatus.textContent = `Saved ${type} clip: ${data.filename}`;
          lblStatus.style.color = 'var(--emerald)';
        }
        await loadKiwiTrainerStatus();
      } catch (err) {
        if (lblStatus) {
          lblStatus.textContent = `Error: ${err.message}`;
          lblStatus.style.color = 'var(--rose)';
        }
      } finally {
        if (btnRecordPos) btnRecordPos.disabled = false;
        if (btnRecordNeg) btnRecordNeg.disabled = false;
      }
    };

    if (btnRecordPos) {
      btnRecordPos.onclick = () => record('positive', 1.8, "Recording 1.8s... Speak 'KIWI' now!");
    }

    if (btnRecordNeg) {
      btnRecordNeg.onclick = () => record('negative', 2.0, "Recording 2.0s... Stay silent or make room noise!");
    }

    const btnTrain = document.getElementById('btnTrainerTrainAndBuild');
    if (btnTrain) {
      btnTrain.onclick = async () => {
        btnTrain.disabled = true;
        btnTrain.textContent = 'Training KIWI Model (Please wait)...';
        try {
          const res = await fetch('/api/kiwi_trainer/train?apply_threshold=true', { method: 'POST' });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Training failed');
          if (data.evaluation) {
            renderEvaluationResults(data.evaluation);
          }
          alert(`🎉 SUCCESS! Custom KIWI model trained and exported to models/kiwi.onnx!\n\nTraining Time: ${data.training_time_s}s\nPositive Clips: ${data.positive_clips}\nNegative Clips: ${data.negative_clips}\nCalibrated Threshold: ${data.evaluation.recommended.threshold}\n\nKIWI wake word detection is now active!`);
          await loadInitialStatus();
          await loadKiwiTrainerStatus();
        } catch (err) {
          alert(`Training error: ${err.message}`);
        } finally {
          btnTrain.disabled = false;
          btnTrain.textContent = '🚀 Train & Build models/kiwi.onnx';
        }
      };
    }

    if (btnRefresh) {
      btnRefresh.onclick = loadKiwiTrainerStatus;
    }

    if (btnAutoCal) {
      btnAutoCal.onclick = async () => {
        btnAutoCal.disabled = true;
        btnAutoCal.textContent = 'Calibrating...';
        try {
          const res = await fetch('/api/kiwi_trainer/calibrate?apply_threshold=true', { method: 'POST' });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Calibration failed');
          renderEvaluationResults(data);
          alert(`Calibration complete!\nRecommended threshold: ${data.recommended.threshold}\nF1 Score: ${(data.recommended.f1 * 100).toFixed(1)}%\nPrecision: ${(data.recommended.precision * 100).toFixed(1)}%\nRecall: ${(data.recommended.recall * 100).toFixed(1)}%\nThreshold applied automatically.`);
          await loadInitialStatus();
        } catch (err) {
          alert(`Calibration error: ${err.message}`);
        } finally {
          btnAutoCal.disabled = false;
          btnAutoCal.textContent = '⚡ Calibrate KIWI Threshold on Dataset';
        }
      };
    }

    loadKiwiTrainerStatus();
  }

  async function loadKiwiTrainerStatus() {
    try {
      const res = await fetch('/api/kiwi_trainer/status');
      const data = await res.json();
      
      const badgePos = document.getElementById('badgeTrainerPos');
      const badgeNeg = document.getElementById('badgeTrainerNeg');
      const lblPos = document.getElementById('lblPosCount');
      const lblNeg = document.getElementById('lblNegCount');

      if (badgePos) badgePos.textContent = `${data.positive_count} Positive Clips`;
      if (badgeNeg) badgeNeg.textContent = `${data.negative_count} Negative Clips`;
      if (lblPos) lblPos.textContent = data.positive_count;
      if (lblNeg) lblNeg.textContent = data.negative_count;

      const renderList = (elId, clips, type) => {
        const el = document.getElementById(elId);
        if (!el) return;
        if (!clips || !clips.length) {
          el.innerHTML = `<div style="color:var(--text-dim); padding:8px; text-align:center;">No ${type} clips recorded yet</div>`;
          return;
        }
        el.innerHTML = clips.map(c => `
          <div style="display:flex; justify-content:space-between; align-items:center; padding:4px 6px; border-bottom:1px solid rgba(255,255,255,0.05);">
            <div style="display:flex; align-items:center; gap:6px;">
              <button class="term-btn" onclick="const a = new Audio('${c.url}'); a.play();" style="padding:1px 6px; font-size:10px;">▶</button>
              <span style="font-family:var(--font-mono); font-size:11px;">${c.filename}</span>
            </div>
            <div style="display:flex; align-items:center; gap:8px;">
              <span style="color:var(--text-dim); font-size:10px;">${c.duration}s</span>
              <button class="term-btn" onclick="window.WakeWordLab.deleteClip('${c.filename}', '${type}')" style="color:var(--rose); padding:1px 4px; font-size:10px;" title="Delete clip">✕</button>
            </div>
          </div>
        `).join('');
      };

      renderList('listPosClips', data.positive_clips, 'positive');
      renderList('listNegClips', data.negative_clips, 'negative');
    } catch (e) {}
  }

  async function deleteClip(filename, clipType) {
    if (!confirm(`Delete clip ${filename}?`)) return;
    try {
      await fetch(`/api/kiwi_trainer/clip?filename=${encodeURIComponent(filename)}&clip_type=${clipType}`, { method: 'DELETE' });
      await loadKiwiTrainerStatus();
    } catch (e) {
      alert(`Delete error: ${e.message}`);
    }
  }

  async function loadInitialStatus() {
    try {
      const cfgRes = await fetch('/api/config');
      const cfg = await cfgRes.json();
      if (cfg && cfg.wakeword) {
        const inpThresh = document.getElementById('inpOwwThreshold');
        if (inpThresh && cfg.wakeword.threshold) inpThresh.value = cfg.wakeword.threshold;
        const inpVad = document.getElementById('inpVadThreshold');
        if (inpVad && cfg.wakeword.vad_threshold) inpVad.value = cfg.wakeword.vad_threshold;
      }
      const res = await fetch('/api/wakeword/status');
      const data = await res.json();
      if (data.porcupine && data.porcupine.access_key_masked) {
        const inpKey = document.getElementById('inpPorcupineKey');
        if (inpKey) inpKey.value = data.porcupine.access_key_masked;
      }
    } catch (e) {}
  }

  function renderEvaluationResults(data) {
    const container = document.getElementById('evalResultsContainer');
    const tbody = document.getElementById('evalTableBody');
    if (!container || !tbody) return;
    container.style.display = 'block';

    const bestThresh = data.recommended ? data.recommended.threshold : null;
    tbody.innerHTML = (data.thresholds || []).map(row => {
      const isBest = row.threshold === bestThresh;
      const highlight = isBest ? 'style="background:rgba(56,189,248,0.15); font-weight:bold;"' : '';
      return `<tr ${highlight}>
        <td>${row.threshold.toFixed(2)} ${isBest ? '★ (Best)' : ''}</td>
        <td>${row.tp}</td>
        <td>${row.fp}</td>
        <td>${row.fn}</td>
        <td>${(row.precision * 100).toFixed(1)}%</td>
        <td>${(row.recall * 100).toFixed(1)}%</td>
        <td>${(row.f1 * 100).toFixed(1)}%</td>
      </tr>`;
    }).join('');
  }

  function handleVadUpdate(data) {
    const val = document.getElementById('valVadProb');
    const bar = document.getElementById('barVadProb');
    const badge = document.getElementById('badgeVadStatus');
    if (val) val.textContent = data.speech_prob.toFixed(2);
    if (bar) bar.style.width = `${Math.min(100, data.speech_prob * 100)}%`;
    if (badge) {
      if (data.is_speaking) {
        badge.className = 'pill pill-emerald';
        badge.textContent = 'SPEECH DETECTED';
      } else {
        badge.className = 'pill pill-rose';
        badge.textContent = 'SILENCE / NO SPEECH';
      }
    }
  }

  function handleWakeScoreUpdate(data) {
    const val = document.getElementById('valWakeScore');
    const bar = document.getElementById('barWakeScore');
    const lat = document.getElementById('lblWakeLatency');
    if (val) val.textContent = data.score.toFixed(3);
    if (bar) bar.style.width = `${Math.min(100, data.score * 100)}%`;
    if (lat && data.latency_ms) lat.textContent = `${data.latency_ms.toFixed(1)} ms`;
  }

  function handleWakeDetected(data) {
    const count = document.getElementById('lblWakeTotalCount');
    if (count) count.textContent = data.count;
  }

  function setListeningState(active) {
    isListening = active;
    const btnToggle = document.getElementById('btnToggleListening');
    if (btnToggle) {
      btnToggle.textContent = active ? 'Stop Continuous Listening' : 'Start Continuous Listening';
      btnToggle.className = active ? 'btn btn-danger' : 'btn btn-emerald';
    }
  }

  return { init, handleVadUpdate, handleWakeScoreUpdate, handleWakeDetected, setListeningState, deleteClip, loadKiwiTrainerStatus };
})();

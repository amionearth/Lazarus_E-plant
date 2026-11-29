// TTS Lab module (Piper, Kokoro, TinyVoca comparison with Kid Voice Modeling)
window.TtsLab = (function() {
  let activeEngine = 'piper';
  let engineStatus = {};

  const GUIDES = {
    piper: `
      <strong>Piper Neural TTS:</strong> Ultra-fast local neural TTS running on CPU.<br>
      • Voices: Scans <code>models/</code> for <code>*.onnx</code> + companion <code>*.onnx.json</code> files.<br>
      • Kid Voice Mode: Formants and fundamental pitch shifted upward (+4.5 semitones) for child articulation.<br>
      • Speed (length_scale) and volume are natively controlled.
    `,
    kokoro: `
      <strong>Kokoro-82M ONNX:</strong> High-fidelity 82M American English speech synthesis model.<br>
      • Files required: <code>models/kokoro-v1.0.onnx</code> and <code>models/voices-v1.0.bin</code>.<br>
      • Voices: af_heart, af_bella, af_nicole, af_sky, am_adam, am_michael, etc.<br>
      • Kid Voice Mode: Dynamic DSP vocal-tract transposition applied to produce natural child prosody.
    `,
    tinyvoca: `
      <strong>TinyVoca (4.5M Lightweight DSP TTS):</strong> Ultra-lightweight 4.5M parameter DSP model.<br>
      • Status: Requires external GitHub packages and model weights.<br>
      • One-click installer: Run <code>.\\scripts\\install_tinyvoca.ps1</code> in PowerShell.<br>
      • Checkpoint required: <code>models/tiny-voca.pt</code> and <code>models/tiny-voca/phonemizer</code>.
    `
  };

  function init() {
    const selEngine = document.getElementById('selTtsEngine');
    const rngSpeed = document.getElementById('rngTtsSpeed');
    const rngPitch = document.getElementById('rngTtsPitch');
    const rngVolume = document.getElementById('rngTtsVolume');
    const chkKid = document.getElementById('chkKidVoiceMode');

    if (selEngine) {
      selEngine.onchange = () => {
        activeEngine = selEngine.value;
        updateEngineUI();
      };
    }

    if (rngSpeed) {
      rngSpeed.oninput = () => { document.getElementById('valTtsSpeed').textContent = rngSpeed.value; };
    }
    if (rngPitch) {
      rngPitch.oninput = () => {
        const val = parseFloat(rngPitch.value);
        document.getElementById('valTtsPitch').textContent = (val > 0 ? '+' : '') + val;
      };
    }
    if (rngVolume) {
      rngVolume.oninput = () => { document.getElementById('valTtsVolume').textContent = Math.round(rngVolume.value * 100); };
    }

    // Kid Voice Persona Presets
    const setPreset = (pitch, speed, isKid) => {
      if (rngPitch) {
        rngPitch.value = pitch;
        document.getElementById('valTtsPitch').textContent = (pitch > 0 ? '+' : '') + pitch;
      }
      if (rngSpeed) {
        rngSpeed.value = speed;
        document.getElementById('valTtsSpeed').textContent = speed;
      }
      if (chkKid) chkKid.checked = isKid;
      const note = document.getElementById('lblPitchNote');
      if (note) {
        note.textContent = isKid ? 'Child voice pitch transposition active' : 'Normal adult pitch';
        note.style.color = isKid ? 'var(--cyan)' : 'var(--text-dim)';
      }
    };

    const btnPresetKid = document.getElementById('btnPresetKid');
    if (btnPresetKid) btnPresetKid.onclick = () => setPreset(4.5, 1.15, true);

    const btnPresetRobotKid = document.getElementById('btnPresetRobotKid');
    if (btnPresetRobotKid) btnPresetRobotKid.onclick = () => setPreset(5.5, 1.20, true);

    const btnPresetTinySprout = document.getElementById('btnPresetTinySprout');
    if (btnPresetTinySprout) btnPresetTinySprout.onclick = () => setPreset(6.5, 1.10, true);

    const btnPresetNatural = document.getElementById('btnPresetNatural');
    if (btnPresetNatural) btnPresetNatural.onclick = () => setPreset(0.0, 1.0, false);

    if (chkKid) {
      chkKid.onchange = () => {
        if (chkKid.checked) {
          setPreset(4.5, 1.15, true);
        } else {
          setPreset(0.0, 1.0, false);
        }
      };
    }

    const btnGenerate = document.getElementById('btnTtsGenerate');
    if (btnGenerate) {
      btnGenerate.onclick = async () => {
        const text = document.getElementById('txtTtsInput').value.trim();
        if (!text) { alert('Enter some text to synthesize.'); return; }

        // Graceful handling if TinyVoca is selected but not installed
        if (activeEngine === 'tinyvoca' && engineStatus['tinyvoca'] && !engineStatus['tinyvoca'].ready) {
          const switchPiper = confirm(
            "TinyVoca is an optional 4.5M DSP model that requires extra git packages.\n\n" +
            "To install TinyVoca, run: .\\scripts\\install_tinyvoca.ps1\n\n" +
            "Would you like to automatically switch to Piper (which is installed and supports Kid Voice)?"
          );
          if (switchPiper) {
            selEngine.value = 'piper';
            activeEngine = 'piper';
            updateEngineUI();
          } else {
            return;
          }
        }

        const voice = document.getElementById('selTtsVoice').value;
        const speed = parseFloat(rngSpeed.value) || 1.0;
        const pitch = parseFloat(rngPitch.value) || 0.0;
        const volume = parseFloat(rngVolume.value) || 1.0;
        const kid_mode = chkKid ? chkKid.checked : true;

        btnGenerate.disabled = true;
        btnGenerate.textContent = 'Generating...';
        document.getElementById('ttsMetricsSummary').textContent = 'Synthesizing speech on CPU...';

        try {
          const res = await fetch('/api/tts/generate', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ engine: activeEngine, text, voice, speed, pitch, volume, kid_mode })
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Generation failed');
          showTtsResult(data);
          if (window.Charts) window.Charts.loadBenchmarks();
        } catch (err) {
          alert(`TTS (${activeEngine}): ${err.message}`);
          document.getElementById('ttsMetricsSummary').textContent = `Failed: ${err.message}`;
        } finally {
          btnGenerate.disabled = false;
          btnGenerate.textContent = 'Generate Speech';
        }
      };
    }

    const btnDl = document.getElementById('btnTtsDownloadModel');
    if (btnDl) {
      btnDl.onclick = async () => {
        if (activeEngine === 'tinyvoca') {
          alert('To install TinyVoca and download weights, run in PowerShell:\n.\\scripts\\install_tinyvoca.ps1');
          return;
        }
        btnDl.disabled = true;
        btnDl.textContent = 'Starting Download...';
        try {
          const fd = new FormData();
          fd.append('engine', activeEngine);
          const res = await fetch('/api/tts/download_model', { method: 'POST', body: fd });
          const data = await res.json();
          alert(data.message || 'Download started in background. Watch the Terminal for progress.');
        } catch (err) {
          alert(`Download failed: ${err.message}`);
        } finally {
          btnDl.disabled = false;
          btnDl.textContent = 'Download Model Weights';
        }
      };
    }

    const btnUnload = document.getElementById('btnTtsUnload');
    if (btnUnload) {
      btnUnload.onclick = async () => {
        await fetch(`/api/models/unload/${activeEngine}`, { method: 'POST' });
        alert(`Unloaded ${activeEngine} from memory.`);
        loadStatus();
      };
    }

    loadStatus();
  }

  async function loadStatus() {
    try {
      const res = await fetch('/api/tts/status');
      const data = await res.json();
      engineStatus = data.engines || {};
      updateEngineUI();
    } catch (e) {}
  }

  function updateEngineUI() {
    const badge = document.getElementById('ttsEngineBadge');
    const statusBadge = document.getElementById('ttsModelStatusBadge');
    const guideBox = document.getElementById('ttsGuideContent');
    const selVoice = document.getElementById('selTtsVoice');

    if (badge) badge.textContent = activeEngine.toUpperCase();
    if (guideBox) guideBox.innerHTML = GUIDES[activeEngine] || '';

    const st = engineStatus[activeEngine];
    if (st && statusBadge) {
      if (st.ready) {
        statusBadge.className = 'pill pill-emerald';
        statusBadge.textContent = 'READY (INSTALLED & MODEL PRESENT)';
      } else if (st.installed) {
        statusBadge.className = 'pill pill-amber';
        statusBadge.textContent = 'INSTALLED · MODEL WEIGHTS MISSING';
      } else {
        statusBadge.className = 'pill pill-rose';
        statusBadge.textContent = 'PACKAGE NOT INSTALLED (OPTIONAL)';
      }
    }

    // Populate voices
    if (selVoice) {
      selVoice.innerHTML = '';
      if (activeEngine === 'kokoro') {
        const voices = st && st.voices ? st.voices : ['af_heart', 'af_bella', 'am_adam', 'am_michael'];
        voices.forEach(v => {
          const opt = document.createElement('option');
          opt.value = v;
          opt.textContent = v;
          selVoice.appendChild(opt);
        });
      } else if (activeEngine === 'piper') {
        const voices = st && st.available_voices ? st.available_voices : [];
        if (voices.length === 0) {
          const opt = document.createElement('option');
          opt.value = '';
          opt.textContent = 'No local Piper models found (Click Download)';
          selVoice.appendChild(opt);
        } else {
          voices.forEach(v => {
            const opt = document.createElement('option');
            opt.value = v.path;
            opt.textContent = v.name;
            selVoice.appendChild(opt);
          });
        }
      } else if (activeEngine === 'tinyvoca') {
        ['F2', 'M2'].forEach(v => {
          const opt = document.createElement('option');
          opt.value = v;
          opt.textContent = `Preset Voice: ${v}`;
          selVoice.appendChild(opt);
        });
      }
    }
  }

  function showTtsResult(data) {
    const box = document.getElementById('ttsOutputBox');
    const player = document.getElementById('ttsAudioPlayer');
    const dlBtn = document.getElementById('btnTtsDownloadWav');
    const summary = document.getElementById('ttsMetricsSummary');

    if (box && player && dlBtn) {
      box.style.display = 'block';
      player.src = data.audio_url;
      player.play();
      dlBtn.href = data.audio_url;
      dlBtn.download = `sprout_${data.engine}_${Date.now()}.wav`;
    }

    if (summary) {
      const kidTag = data.kid_mode ? ' | 🧒 Kid Voice' : '';
      summary.textContent = `RTF: ${data.rtf} | Time: ${data.generation_time}s | Audio: ${data.audio_duration}s${kidTag} | RAM: ${data.ram_mb} MB`;
    }
  }

  return { init, loadStatus, showTtsResult };
})();

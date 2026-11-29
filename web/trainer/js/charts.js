// Charts module (Chart.js wrapper for Benchmarks)
window.Charts = (function() {
  let chartRtf = null;
  let chartLatency = null;

  function init() {
    const ctxRtf = document.getElementById('chartRtf');
    const ctxLatency = document.getElementById('chartLatency');
    if (!ctxRtf || !ctxLatency || typeof Chart === 'undefined') return;

    chartRtf = new Chart(ctxRtf, {
      type: 'bar',
      data: {
        labels: [],
        datasets: [{
          label: 'Real-Time Factor (RTF - lower is faster)',
          data: [],
          backgroundColor: 'rgba(56, 189, 248, 0.4)',
          borderColor: '#38bdf8',
          borderWidth: 1
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          y: { beginAtZero: true, grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8' } },
          x: { grid: { display: false }, ticks: { color: '#94a3b8' } }
        },
        plugins: { legend: { labels: { color: '#f1f5f9' } } }
      }
    });

    chartLatency = new Chart(ctxLatency, {
      type: 'bar',
      data: {
        labels: [],
        datasets: [{
          label: 'Inference Latency (seconds)',
          data: [],
          backgroundColor: 'rgba(168, 85, 247, 0.4)',
          borderColor: '#a855f7',
          borderWidth: 1
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          y: { beginAtZero: true, grid: { color: 'rgba(255,255,255,0.05)' }, ticks: { color: '#94a3b8' } },
          x: { grid: { display: false }, ticks: { color: '#94a3b8' } }
        },
        plugins: { legend: { labels: { color: '#f1f5f9' } } }
      }
    });

    loadBenchmarks();

    const btnRefresh = document.getElementById('btnRefreshBenchmarks');
    if (btnRefresh) btnRefresh.onclick = loadBenchmarks;

    const btnClear = document.getElementById('btnClearBenchmarks');
    if (btnClear) btnClear.onclick = async () => {
      await fetch('/api/benchmarks', { method: 'DELETE' });
      loadBenchmarks();
    };
  }

  async function loadBenchmarks() {
    try {
      const res = await fetch('/api/benchmarks');
      const data = await res.json();
      renderTable(data);
      updateCharts(data);
    } catch (e) {}
  }

  function renderTable(data) {
    const tbody = document.getElementById('benchmarksTableBody');
    if (!tbody) return;
    if (!data || data.length === 0) {
      tbody.innerHTML = `<tr><td colspan="10" style="text-align:center;color:var(--text-dim)">No benchmarks recorded yet</td></tr>`;
      return;
    }

    tbody.innerHTML = data.map(item => {
      const statusPill = item.success ? `<span class="pill pill-emerald">OK</span>` : `<span class="pill pill-rose">ERR</span>`;
      const timeStr = item.timestamp ? item.timestamp.replace('T', ' ').substring(0, 19) : '—';
      return `<tr>
        <td>#${item.id}</td>
        <td><span class="pill pill-cyan">${item.model_type.toUpperCase()}</span></td>
        <td><strong>${item.model_name}</strong></td>
        <td>${item.inference_time ? item.inference_time.toFixed(3) : '0.000'}</td>
        <td>${item.audio_duration ? item.audio_duration.toFixed(2) : '0.00'}</td>
        <td><strong>${item.rtf ? item.rtf.toFixed(3) : '0.000'}</strong></td>
        <td>${item.cpu_percent ? item.cpu_percent.toFixed(1) : '0.0'}%</td>
        <td>${item.ram_mb ? item.ram_mb.toFixed(1) : '0.0'} MB</td>
        <td>${statusPill}</td>
        <td style="color:var(--text-dim); font-size:11px;">${timeStr}</td>
      </tr>`;
    }).join('');
  }

  function updateCharts(data) {
    if (!chartRtf || !chartLatency || !data) return;
    const recent = data.slice(0, 10).reverse();
    const labels = recent.map(r => `${r.model_name} (#${r.id})`);
    const rtfs = recent.map(r => r.rtf || 0);
    const latencies = recent.map(r => r.inference_time || 0);

    chartRtf.data.labels = labels;
    chartRtf.data.datasets[0].data = rtfs;
    chartRtf.update();

    chartLatency.data.labels = labels;
    chartLatency.data.datasets[0].data = latencies;
    chartLatency.update();
  }

  return { init, loadBenchmarks };
})();

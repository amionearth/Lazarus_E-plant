// Terminal module
window.Terminal = (function() {
  let logs = [];
  let currentFilter = 'ALL';
  let autoScroll = true;
  const screen = document.getElementById('termScreen');

  function render() {
    if (!screen) return;
    const filtered = currentFilter === 'ALL' ? logs : logs.filter(l => l.component === currentFilter);
    screen.innerHTML = filtered.map(item => {
      const compClass = `log-${item.component}` || '';
      return `<div class="log-line"><span class="log-time">[${item.time}]</span> <span class="${compClass}">[${item.component}]</span> ${escapeHtml(item.message)}</div>`;
    }).join('');

    if (autoScroll) {
      screen.scrollTop = screen.scrollHeight;
    }
  }

  function addLog(item) {
    logs.push(item);
    if (logs.length > 2000) logs.shift();
    if (currentFilter === 'ALL' || item.component === currentFilter) {
      const compClass = `log-${item.component}` || '';
      const line = document.createElement('div');
      line.className = 'log-line';
      line.innerHTML = `<span class="log-time">[${item.time}]</span> <span class="${compClass}">[${item.component}]</span> ${escapeHtml(item.message)}`;
      screen.appendChild(line);
      if (autoScroll) {
        screen.scrollTop = screen.scrollHeight;
      }
    }
  }

  function escapeHtml(str) {
    if (!str) return '';
    return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  }

  function init() {
    document.querySelectorAll('.term-filters button').forEach(btn => {
      btn.onclick = () => {
        document.querySelectorAll('.term-filters button').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentFilter = btn.dataset.filter;
        render();
      };
    });

    const btnClear = document.getElementById('btnTermClear');
    if (btnClear) {
      btnClear.onclick = async () => {
        logs = [];
        if (screen) screen.innerHTML = '';
        await fetch('/api/logs', { method: 'DELETE' });
      };
    }

    const btnAutoScroll = document.getElementById('btnTermAutoScroll');
    if (btnAutoScroll) {
      btnAutoScroll.onclick = () => {
        autoScroll = !autoScroll;
        btnAutoScroll.textContent = `Auto-scroll: ${autoScroll ? 'ON' : 'OFF'}`;
        btnAutoScroll.classList.toggle('active', autoScroll);
      };
    }

    const btnCopy = document.getElementById('btnTermCopy');
    if (btnCopy) {
      btnCopy.onclick = () => {
        const text = logs.map(l => `[${l.time}] [${l.component}] ${l.message}`).join('\n');
        navigator.clipboard.writeText(text);
        btnCopy.textContent = 'Copied!';
        setTimeout(() => { btnCopy.textContent = 'Copy Logs'; }, 1500);
      };
    }

    const btnExport = document.getElementById('btnTermExport');
    if (btnExport) {
      btnExport.onclick = () => {
        const text = logs.map(l => `[${l.time}] [${l.component}] ${l.message}`).join('\n');
        const blob = new Blob([text], { type: 'text/plain' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `sprout_logs_${Date.now()}.txt`;
        a.click();
        URL.revokeObjectURL(url);
      };
    }

    // Initial load
    fetch('/api/logs').then(r => r.json()).then(data => {
      if (Array.isArray(data)) {
        logs = data;
        render();
      }
    }).catch(() => {});
  }

  return { init, addLog, getLogs: () => logs };
})();

function escapeIFrame(s) {
  return s
    .replace(/&/g, '&')
    .replace(/</g, '<')
    .replace(/>/g, '>')
    .replace(/"/g, '"')
    .replace(/'/g, '&#39;');
}

async function renderReports() {
  const el = document.getElementById('section-reports');
  loading('section-reports');
  el.innerHTML = `
    <h2>📄 Reports</h2>

    <div class="grid-2">
      <div class="card">
        <div class="card-title" style="margin-bottom:0.75rem">Weekly Report</div>
        <div class="form-group" style="margin-bottom:0.75rem">
          <label>Period (days)</label>
          <input type="number" id="report-days" value="7" min="1" max="90" />
        </div>
        <div class="form-row">
          <button class="btn-primary" onclick="viewReport('json')">📋 View JSON</button>
          <button class="btn" onclick="viewReport('html')">🌐 View HTML</button>
          <button class="btn-warn" onclick="sendReport()">✈ Send to Telegram</button>
        </div>
        <div id="report-result"></div>
      </div>

      <div class="card">
        <div class="card-title">Report Preview</div>
        <div id="report-preview" class="empty-state">Generate a report to see preview</div>
      </div>
    </div>
  `;
}

async function viewReport(fmt) {
  const days = document.getElementById('report-days').value;
  const preview = document.getElementById('report-preview');
  preview.innerHTML = '⏳ Loading...';
  try {
    if (fmt === 'html') {
      const html = await api('/reports/weekly?days=' + days + '&fmt=html');
      preview.innerHTML = '<iframe srcdoc="' + escapeIFrame(html) + '" style="width:100%;height:500px;border:none;border-radius:0.5rem;background:#fff"></iframe>';
    } else {
      const data = await api('/reports/weekly?days=' + days);
      preview.innerHTML = '<pre style="color:var(--text2);max-height:400px;overflow:auto">' + JSON.stringify(data, null, 2) + '</pre>';
    }
  } catch (e) {
    preview.innerHTML = '<span style="color:var(--danger)">❌ ' + e.message + '</span>';
    toast(e.message, 'error');
  }
}

async function sendReport() {
  try {
    const data = await api('/reports/generate-and-send', { method: 'POST' });
    toast('Report ' + data.status + ' (' + data.period + ')', 'success');
  } catch (e) { toast(e.message, 'error'); }
}
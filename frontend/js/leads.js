async function renderLeads() {
  const el = document.getElementById('section-leads');
  loading('section-leads');
  try {
    const leads = await api('/leads/');

    el.innerHTML = `
      <div class="flex-between">
        <h2>👥 Leads</h2>
        <button class="btn-primary" onclick="exportLeads()">⬇ Export CSV</button>
      </div>

      <div class="action-bar">
        <div class="form-group">
          <label>Filter by status</label>
          <select id="lead-filter" onchange="renderLeads()">
            <option value="">All</option>
            <option value="new">New</option>
            <option value="contacted">Contacted</option>
            <option value="qualified">Qualified</option>
            <option value="converted">Converted</option>
            <option value="lost">Lost</option>
          </select>
        </div>
      </div>

      ${leads.length === 0 ? '<div class="empty-state">No leads yet</div>' : `
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Source</th><th>Username</th><th>Trigger</th><th>Status</th><th>Date</th><th>Actions</th></tr></thead>
          <tbody>
            ${leads.map(l => `
              <tr>
                <td>${l.id}</td>
                <td><span class="badge badge-blue">${Utils.escapeHtml(l.source || '—')}</span></td>
                <td>${Utils.escapeHtml(l.username || '—')}</td>
                <td>${Utils.escapeHtml((l.trigger_text || '').slice(0, 40))}</td>
                <td><span class="badge ${statusBadge(l.status)}">${Utils.escapeHtml(l.status || 'new')}</span></td>
                <td>${l.created_at ? new Date(l.created_at).toLocaleDateString() : '—'}</td>
                <td>
                  <select class="lead-status-select" data-id="${l.id}" onchange="updateLeadStatus(this)">
                    <option value="new" ${l.status === 'new' ? 'selected' : ''}>New</option>
                    <option value="contacted" ${l.status === 'contacted' ? 'selected' : ''}>Contacted</option>
                    <option value="qualified" ${l.status === 'qualified' ? 'selected' : ''}>Qualified</option>
                    <option value="converted" ${l.status === 'converted' ? 'selected' : ''}>Converted</option>
                    <option value="lost" ${l.status === 'lost' ? 'selected' : ''}>Lost</option>
                  </select>
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`}
    `;
  } catch (e) {
    el.innerHTML = `<div class="empty-state">❌ ${Utils.escapeHtml(e.message)}</div>`;
  }
}

function statusBadge(status) {
  switch (status) {
    case 'new': return 'badge-blue';
    case 'contacted': return 'badge-yellow';
    case 'qualified': return 'badge-green';
    case 'converted': return 'badge-green';
    case 'lost': return 'badge-red';
    default: return 'badge-gray';
  }
}

async function updateLeadStatus(sel) {
  const id = sel.dataset.id;
  const status = sel.value;
  try {
    await api(`/leads/${id}/status?new_status=${status}`, { method: 'PATCH' });
    toast(`Lead #${id} → ${status}`, 'success');
    renderLeads();
  } catch (e) { toast(e.message, 'error'); }
}

async function exportLeads() {
  try {
    const blob = await api('/leads/export.csv');
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'leads.csv';
    a.click();
    URL.revokeObjectURL(url);
    toast('CSV downloaded', 'success');
  } catch (e) { toast(e.message, 'error'); }
}
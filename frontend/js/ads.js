async function renderAds() {
  const el = document.getElementById('section-ads');
  loading('section-ads');
  try {
    const campaigns = await api('/ads/campaigns');

    el.innerHTML = `
      <h2>📢 Ad Campaigns</h2>

      <div class="card" style="margin-bottom:1.5rem">
        <div class="card-title" style="margin-bottom:0.75rem">Create Campaign</div>
        <div class="form-row">
          <div class="form-group">
            <label>Name</label>
            <input type="text" id="ad-name" placeholder="Campaign name" />
          </div>
          <div class="form-group">
            <label>Objective</label>
            <select id="ad-objective">
              <option value="traffic">Traffic</option>
              <option value="engagement">Engagement</option>
              <option value="leads">Leads</option>
              <option value="sales">Sales</option>
            </select>
          </div>
          <div class="form-group">
            <label>Daily Budget ($)</label>
            <input type="number" id="ad-budget" value="5" min="5" step="1" />
          </div>
          <button class="btn-primary" onclick="createCampaign()">+ Create</button>
        </div>
        <div id="ad-result"></div>
      </div>

      <div class="flex-between">
        <h3 style="margin-bottom:1rem">Campaigns (${campaigns.length})</h3>
        <button class="btn-warn" onclick="optimizeCampaigns()">⚡ Auto-Optimize</button>
      </div>

      ${campaigns.length === 0 ? '<div class="empty-state">No campaigns</div>' : `
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Name</th><th>Objective</th><th>Budget</th><th>Status</th><th>Impr.</th><th>Clicks</th><th>Spend</th><th>ROAS</th><th>Actions</th></tr></thead>
          <tbody>
            ${campaigns.map(c => `
              <tr>
                <td>${c.id}</td>
                <td>${c.name}</td>
                <td><span class="badge badge-blue">${c.objective}</span></td>
                <td>$${c.budget_daily || 0}/d</td>
                <td><span class="badge ${c.status === 'active' ? 'badge-green' : c.status === 'paused' ? 'badge-yellow' : 'badge-gray'}">${c.status}</span></td>
                <td>${c.impressions || 0}</td>
                <td>${c.clicks || 0}</td>
                <td>$${(c.spend || 0).toFixed(2)}</td>
                <td>${c.roas ? c.roas.toFixed(2) : '—'}</td>
                <td>
                  ${c.status === 'active' ? `<button class="btn-sm btn-warn" onclick="toggleCampaign(${c.id},'paused')">⏸ Pause</button>` : ''}
                  ${c.status === 'paused' ? `<button class="btn-sm btn-success" onclick="toggleCampaign(${c.id},'active')">▶ Activate</button>` : ''}
                  <button class="btn-sm btn-primary" onclick="viewInsights(${c.id})">📊 Insights</button>
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`}
      <div id="insights-area"></div>
    `;
  } catch (e) {
    el.innerHTML = `<div class="empty-state">❌ ${e.message}</div>`;
  }
}

async function createCampaign() {
  const name = document.getElementById('ad-name').value;
  const objective = document.getElementById('ad-objective').value;
  const budget = parseFloat(document.getElementById('ad-budget').value);
  const result = document.getElementById('ad-result');
  if (!name) { toast('Enter campaign name', 'error'); return; }
  try {
    const data = await api('/ads/campaigns', {
      method: 'POST',
      body: { name, objective, budget_daily: budget },
    });
    result.innerHTML = `<span style="color:var(--up)">✅ Campaign #${data.id} created</span>`;
    toast('Campaign created', 'success');
    renderAds();
  } catch (e) {
    result.innerHTML = `<span style="color:var(--danger)">❌ ${e.message}</span>`;
    toast(e.message, 'error');
  }
}

async function toggleCampaign(id, status) {
  try {
    await api(`/ads/campaigns/${id}/status`, { method: 'PATCH', body: { status } });
    toast(`Campaign #${id} → ${status}`, 'success');
    renderAds();
  } catch (e) { toast(e.message, 'error'); }
}

async function optimizeCampaigns() {
  try {
    const data = await api('/ads/optimize', { method: 'POST' });
    toast(data.status || 'Optimized', 'success');
    renderAds();
  } catch (e) { toast(e.message, 'error'); }
}

async function viewInsights(id) {
  try {
    const data = await api(`/ads/campaigns/${id}/insights`);
    const el = document.getElementById('insights-area');
    if (data.detail) {
      el.innerHTML = `<div class="card"><div class="card-title">Insights</div><div class="empty-state">${data.detail}</div></div>`;
      return;
    }
    el.innerHTML = `
      <div class="card">
        <div class="flex-between">
          <div class="card-title">Campaign #${id} Insights</div>
          <button onclick="this.parentElement.parentElement.remove()" style="background:none;border:none;color:var(--text2);cursor:pointer">✕</button>
        </div>
        <div class="grid-3" style="margin-top:0.5rem">
          <div class="metric-card"><div class="metric-value">${data.impressions || 0}</div><div class="metric-label">Impressions</div></div>
          <div class="metric-card"><div class="metric-value">${data.clicks || 0}</div><div class="metric-label">Clicks</div></div>
          <div class="metric-card"><div class="metric-value">$${(data.spend || 0).toFixed(2)}</div><div class="metric-label">Spend</div></div>
        </div>
      </div>`;
  } catch (e) { toast(e.message, 'error'); }
}
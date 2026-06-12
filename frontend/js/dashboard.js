async function renderDashboard() {
  const el = document.getElementById('section-dashboard');
  loading('section-dashboard');
  try {
    const [summary, pending, posts, prospectStats] = await Promise.all([
      api('/analytics/summary'),
      api('/posts/pending'),
      api('/posts/?status=published'),
      api('/prospects/stats').catch(() => ({ total: 0, hot: 0, warm: 0, cold: 0, contacted: 0, converted: 0 })),
    ]);

    el.innerHTML = `
      <h2>📊 Dashboard</h2>
      <div class="grid-4">
        <div class="card">
          <div class="card-title">Published Posts</div>
          <div class="card-value">${summary.published_posts || 0}</div>
        </div>
        <div class="card">
          <div class="card-title">Pending Review</div>
          <div class="card-value">${summary.pending_posts || 0}</div>
        </div>
        <div class="card">
          <div class="card-title">Views (7d)</div>
          <div class="card-value">${summary.views_last_7d || 0}</div>
        </div>
        <div class="card">
          <div class="card-title">Total Leads</div>
          <div class="card-value">${summary.total_leads || 0}</div>
        </div>
      </div>

      <div class="grid-4" style="margin-top:1rem">
        <div class="card" style="border-left:3px solid #f44336">
          <div class="card-title">🔥 Hot Prospects</div>
          <div class="card-value">${prospectStats.hot || 0}</div>
        </div>
        <div class="card" style="border-left:3px solid #ff9800">
          <div class="card-title">🟡 Warm Prospects</div>
          <div class="card-value">${prospectStats.warm || 0}</div>
        </div>
        <div class="card" style="border-left:3px solid #4f8ef7">
          <div class="card-title">💬 Contacted</div>
          <div class="card-value">${prospectStats.contacted || 0}</div>
        </div>
        <div class="card" style="border-left:3px solid #22c55e">
          <div class="card-title">✅ Converted</div>
          <div class="card-value">${prospectStats.converted || 0}</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="flex-between">
            <div class="card-title">Pending Posts</div>
            <a href="#posts" class="btn btn-warn" onclick="event.preventDefault();location.hash='posts'">Review →</a>
          </div>
          ${pending.length === 0 ? '<div class="empty-state">No pending posts</div>' : pending.slice(0, 5).map(p => `
            <div style="padding:0.5rem 0;border-bottom:1px solid var(--border);display:flex;justify-content:space-between">
              <span>${(p.text || '').slice(0, 60)}</span>
              <span class="badge badge-yellow">pending</span>
            </div>
          `).join('')}
        </div>

        <div class="card">
          <div class="card-title">Recent Published</div>
          ${posts.length === 0 ? '<div class="empty-state">No published posts</div>' : posts.slice(0, 5).map(p => `
            <div style="padding:0.5rem 0;border-bottom:1px solid var(--border);display:flex;justify-content:space-between">
              <span>${(p.text || '').slice(0, 60)}</span>
              <span class="badge badge-green">published</span>
            </div>
          `).join('')}
        </div>
      </div>
    `;
  } catch (e) {
    el.innerHTML = `<div class="empty-state">❌ ${e.message}</div>`;
  }
}
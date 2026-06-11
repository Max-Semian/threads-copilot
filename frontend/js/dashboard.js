async function renderDashboard() {
  const el = document.getElementById('section-dashboard');
  loading('section-dashboard');
  try {
    const [summary, pending, posts] = await Promise.all([
      api('/analytics/summary'),
      api('/posts/pending'),
      api('/posts/?status=published'),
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
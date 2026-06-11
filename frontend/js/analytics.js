let chartInstance = null;

async function renderAnalytics() {
  const el = document.getElementById('section-analytics');
  loading('section-analytics');
  try {
    const [summary, posts, top] = await Promise.all([
      api('/analytics/summary'),
      api('/analytics/posts?days=7'),
      api('/analytics/top?metric=views&limit=10'),
    ]);

    el.innerHTML = `
      <h2>📈 Analytics</h2>

      <div style="margin-bottom:1rem">
        <button class="btn-primary" id="btn-sync" onclick="syncAnalytics()">🔄 Sync Stats from Threads</button>
        <span id="sync-result" style="margin-left:0.75rem;color:var(--text2);font-size:0.9rem"></span>
      </div>

      <div class="metric-row">
        <div class="metric-card">
          <div class="metric-value">${summary.published_posts || 0}</div>
          <div class="metric-label">Published</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${summary.views_last_7d || 0}</div>
          <div class="metric-label">Views 7d</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${summary.replies_last_7d || 0}</div>
          <div class="metric-label">Replies 7d</div>
        </div>
        <div class="metric-card">
          <div class="metric-value">${summary.pending_posts || 0}</div>
          <div class="metric-label">Pending</div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-title">Views per Post (top 10)</div>
          <div class="chart-wrap">
            <canvas id="chart-views"></canvas>
          </div>
        </div>
        <div class="card">
          <div class="card-title">Top Posts by Views</div>
          ${top.length === 0 ? '<div class="empty-state">No data</div>' : top.map((p, i) => `
            <div style="padding:0.4rem 0;border-bottom:1px solid var(--border);display:flex;justify-content:space-between">
              <span>#${i+1} ${p.title || (p.text || '').slice(0, 50)}</span>
              <span style="color:var(--accent)">${p.views || 0} views</span>
            </div>
          `).join('')}
        </div>
      </div>

      <div class="card" style="margin-top:1.5rem">
        <div class="card-title">Post Metrics (last 7 days)</div>
        ${posts.length === 0 ? '<div class="empty-state">No metrics — click Sync Stats to fetch from Threads</div>' : `
        <div class="table-wrap">
          <table>
            <thead><tr><th>Post</th><th>Views</th><th>Likes</th><th>Replies</th><th>Reposts</th><th>Quotes</th><th>Clicks</th></tr></thead>
            <tbody>
              ${posts.map(p => `
                <tr>
                  <td>${(p.text || '').slice(0, 60)}</td>
                  <td><strong>${p.views || 0}</strong></td>
                  <td>${p.likes || 0}</td>
                  <td><strong>${p.replies || 0}</strong></td>
                  <td>${p.reposts || 0}</td>
                  <td>${p.quotes || 0}</td>
                  <td>${p.clicks || 0}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>`}
      </div>
    `;

    // Chart
    if (top.length > 0) {
      const ctx = document.getElementById('chart-views');
      if (chartInstance) chartInstance.destroy();
      chartInstance = new Chart(ctx, {
        type: 'bar',
        data: {
          labels: top.map((_, i) => `#${i+1}`),
          datasets: [{
            label: 'Views',
            data: top.map(p => p.views || 0),
            backgroundColor: 'rgba(79, 142, 247, 0.6)',
            borderColor: '#4f8ef7',
            borderWidth: 1,
          }],
        },
        options: {
          responsive: true,
          plugins: { legend: { display: false } },
          scales: {
            y: { beginAtZero: true, grid: { color: '#2e3350' }, ticks: { color: '#94a3b8' } },
            x: { grid: { display: false }, ticks: { color: '#94a3b8' } },
          },
        },
      });
    }
  } catch (e) {
    el.innerHTML = `<div class="empty-state">❌ ${e.message}</div>`;
  }
}

async function syncAnalytics() {
  const btn = document.getElementById('btn-sync');
  const result = document.getElementById('sync-result');
  btn.disabled = true;
  result.textContent = '⏳ Syncing...';
  try {
    const data = await api('/analytics/sync', { method: 'POST' });
    result.textContent = `✅ Synced ${data.synced} posts${data.errors ? `, ${data.errors} errors` : ''}`;
    toast('Analytics synced', 'success');
    renderAnalytics();
  } catch (e) {
    result.textContent = `❌ ${e.message}`;
    toast(e.message, 'error');
  }
  btn.disabled = false;
}
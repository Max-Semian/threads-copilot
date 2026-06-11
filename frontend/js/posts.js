async function renderPosts() {
  const el = document.getElementById('section-posts');
  loading('section-posts');
  try {
    const [pending, published] = await Promise.all([
      api('/posts/pending'),
      api('/posts?status=published'),
    ]);

    el.innerHTML = `
      <h2>📝 Posts</h2>

      <div class="card" style="margin-bottom:1.5rem">
        <div class="card-title" style="margin-bottom:0.75rem">Generate AI Posts</div>
        <div class="form-row">
          <div class="form-group">
            <label>Count</label>
            <input type="number" id="gen-count" value="10" min="1" max="25" />
          </div>
          <button class="btn-primary" id="btn-generate">🤖 Generate</button>
        </div>
        <div id="gen-result"></div>
      </div>

      <div class="flex-between">
        <h3 style="margin-bottom:1rem">Pending Review (${pending.length})</h3>
      </div>
      ${pending.length === 0 ? '<div class="empty-state">No pending posts</div>' : `
      <div class="table-wrap" style="margin-bottom:2rem">
        <table>
          <thead><tr><th>ID</th><th>Text</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${pending.map(p => `
              <tr>
                <td>${p.id}</td>
                <td>${(p.text || '').slice(0, 80)}</td>
                <td><span class="badge badge-yellow">pending</span></td>
                <td>
                  <button class="btn-success btn-sm" onclick="approvePost(${p.id})">✓ Approve</button>
                  <button class="btn-danger btn-sm" onclick="rejectPost(${p.id})">✗ Reject</button>
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`}

      <div class="flex-between">
        <h3>Published Posts (${published.length})</h3>
      </div>
      ${published.length === 0 ? '<div class="empty-state">No published posts</div>' : `
      <div class="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Text</th><th>Threads ID</th><th>Published</th><th>Status</th></tr></thead>
          <tbody>
            ${published.slice(0, 50).map(p => `
              <tr>
                <td>${p.id}</td>
                <td>${(p.text || '').slice(0, 80)}</td>
                <td>${p.threads_post_id || '—'}</td>
                <td>${p.published_at ? new Date(p.published_at).toLocaleDateString() : '—'}</td>
                <td><span class="badge badge-green">published</span></td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`}
    `;

    document.getElementById('btn-generate').addEventListener('click', generatePosts);
  } catch (e) {
    el.innerHTML = `<div class="empty-state">❌ ${e.message}</div>`;
  }
}

async function generatePosts() {
  const count = document.getElementById('gen-count').value;
  const btn = document.getElementById('btn-generate');
  const result = document.getElementById('gen-result');
  btn.disabled = true;
  result.innerHTML = 'Generating...';
  try {
    const data = await api('/posts/generate', { method: 'POST', body: { count: parseInt(count) } });
    result.innerHTML = `<span style="color:var(--up)">✅ Generated ${data.count} posts</span>`;
    toast(`Generated ${data.count} posts`, 'success');
    renderPosts();
  } catch (e) {
    result.innerHTML = `<span style="color:var(--danger)">❌ ${e.message}</span>`;
    toast(e.message, 'error');
  }
  btn.disabled = false;
}

async function approvePost(id) {
  try {
    await api(`/posts/${id}/approve`, { method: 'PATCH' });
    toast('Post approved', 'success');
    renderPosts();
  } catch (e) { toast(e.message, 'error'); }
}

async function rejectPost(id) {
  try {
    await api(`/posts/${id}/reject`, { method: 'PATCH' });
    toast('Post rejected', 'info');
    renderPosts();
  } catch (e) { toast(e.message, 'error'); }
}
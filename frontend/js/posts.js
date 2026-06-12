async function renderPosts() {
  const el = document.getElementById('section-posts');
  loading('section-posts');
  try {
    const [pending, approved, published] = await Promise.all([
      api('/posts/pending'),
      api('/posts/?status=approved'),
      api('/posts/?status=published'),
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
                <td><span class="clickable-text" onclick="openPostModal(${p.id})">${(p.text || '').slice(0, 100)}</span></td>
                <td><span class="badge badge-yellow">pending</span></td>
                <td>
                  <div class="table-actions">
                    <button class="btn-success btn-sm" onclick="approvePost(${p.id})">✓ Approve</button>
                    <button class="btn-danger btn-sm" onclick="rejectPost(${p.id})">✗ Reject</button>
                  </div>
                </td>
              </tr>
            `).join('')}
          </tbody>
        </table>
      </div>`}

      <div class="flex-between">
        <h3 style="margin-bottom:1rem">Approved (${approved.length})</h3>
      </div>
      ${approved.length === 0 ? '<div class="empty-state">No approved posts</div>' : `
      <div class="table-wrap" style="margin-bottom:2rem">
        <table>
          <thead><tr><th>ID</th><th>Text</th><th>Status</th><th>Actions</th></tr></thead>
          <tbody>
            ${approved.map(p => `
              <tr>
                <td>${p.id}</td>
                <td><span class="clickable-text" onclick="openPostModal(${p.id})">${(p.text || '').slice(0, 100)}</span></td>
                <td><span class="badge badge-blue">approved</span></td>
                <td>
                  <div class="table-actions">
                    <button class="btn-primary btn-sm" onclick="publishPost(${p.id})">🚀 Publish</button>
                    <button class="btn-danger btn-sm" onclick="rejectPost(${p.id})">✗ Reject</button>
                  </div>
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
                <td><span class="clickable-text" onclick="openPostModal(${p.id})">${(p.text || '').slice(0, 100)}</span></td>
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

let _currentEditPostId = null;

async function openPostModal(id) {
  const overlay = document.getElementById('post-modal');
  const title = document.getElementById('modal-title');
  const body = document.getElementById('modal-body');
  _currentEditPostId = id;
  overlay.classList.remove('hidden');
  title.textContent = '⏳ Loading...';
  body.textContent = '';
  try {
    const post = await api(`/posts/${id}`);
    title.textContent = post.title || `Post #${post.id}`;

    let textVal = escapeHtml(post.text || '');
    let imgVal = escapeHtml(post.image_prompt || '');

    let html = ``;
    if (post.image_url) {
      html += `
        <div class="field-label">Image</div>
        <img src="${post.image_url}" alt="Post image" style="max-width:100%;max-height:400px;border-radius:0.5rem;margin-bottom:0.75rem;border:1px solid var(--border)" />
      `;
    }
    html += `
      <div class="field-label">Text</div>
      <textarea id="edit-text" maxlength="500" rows="5" style="width:100%;margin-bottom:0.75rem;font-size:0.95rem">${textVal}</textarea>
      <div class="field-label">Image Prompt</div>
      <textarea id="edit-image-prompt" rows="3" style="width:100%;margin-bottom:0.75rem;font-size:0.95rem">${imgVal}</textarea>
    `;
    if (post.threads_post_id) {
      html += `
        <div class="field-label">Threads Post ID</div>
        <div class="field-value" style="margin-bottom:0.75rem">${post.threads_post_id}</div>
      `;
    }
    html += `
      <div class="field-label">Status</div>
      <div class="field-value" style="margin-bottom:0.75rem"><span class="badge ${post.status === 'published' ? 'badge-green' : post.status === 'pending' ? 'badge-yellow' : post.status === 'approved' ? 'badge-blue' : 'badge-gray'}">${post.status || '—'}</span></div>
      <div class="field-label">Created</div>
      <div class="field-value" style="margin-bottom:1rem">${post.published_at ? new Date(post.published_at).toLocaleString() : post.created_at ? new Date(post.created_at).toLocaleString() : '—'}</div>
      <div style="display:flex;gap:0.5rem;flex-wrap:wrap">
        <button class="btn-primary" onclick="savePost()">💾 Save</button>
        ${post.image_prompt ? `<button class="btn-success" onclick="generateImageForPost(${post.id})">🖼 Generate Image</button>` : ''}
      </div>
    `;
    body.innerHTML = html;
  } catch (e) {
    title.textContent = 'Error';
    body.innerHTML = `<span style="color:var(--danger)">❌ ${e.message}</span>`;
  }
}

function closeModal() {
  _currentEditPostId = null;
  document.getElementById('post-modal').classList.add('hidden');
}

async function savePost() {
  const id = _currentEditPostId;
  if (!id) return;
  const text = document.getElementById('edit-text').value;
  const imagePrompt = document.getElementById('edit-image-prompt').value;
  try {
    await api(`/posts/${id}`, {
      method: 'PATCH',
      body: { text, image_prompt: imagePrompt },
    });
    toast('Post saved', 'success');
    closeModal();
    renderPosts();
  } catch (e) {
    toast(`Save failed: ${e.message}`, 'error');
  }
}

function escapeHtml(str) {
  const div = document.createElement('div');
  div.textContent = str;
  return div.innerHTML;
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

async function generateImageForPost(id) {
  const btn = window.event?.target;
  if (btn) btn.disabled = true;
  try {
    const data = await api(`/posts/${id}/generate-image`, { method: 'POST' });
    toast(`✅ Image generated: ${data.image_url}`, 'success');
    openPostModal(id);
  } catch (e) {
    toast(`❌ Image generation failed: ${e.message}`, 'error');
    if (btn) btn.disabled = false;
  }
}

async function publishPost(id) {
  const btn = window.event?.target;
  if (btn) btn.disabled = true;
  try {
    const data = await api(`/posts/${id}/publish`, { method: 'POST' });
    toast(`✅ Published! Threads ID: ${data.threads_post_id}`, 'success');
    renderPosts();
  } catch (e) {
    toast(`❌ Publish failed: ${e.message}`, 'error');
    if (btn) btn.disabled = false;
  }
}

/**
 * Keywords module — manage search keywords, negative keywords, blocklist.
 */
const KeywordsModule = {
  activeTab: 'keywords', // keywords | negative | blocklist
  running: new Set(),    // set of keyword IDs currently being searched
  _statusTimeout: null,

  async init() {
    this.cacheElements();
    this.bindEvents();
    this.render();
  },

  cacheElements() {
    this.container = document.getElementById('keywords-container');
  },

  bindEvents() {
    document.getElementById('keywords-tabs')?.addEventListener('click', (e) => {
      const tab = e.target.closest('.tab-btn');
      if (!tab) return;
      this.activeTab = tab.dataset.tab;
      document.querySelectorAll('#keywords-tabs .tab-btn').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      this.render();
    });

    document.getElementById('add-keyword-btn')?.addEventListener('click', () => this.addKeyword());
    document.getElementById('add-negative-btn')?.addEventListener('click', () => this.addNegativeKeyword());
    document.getElementById('add-blocklist-btn')?.addEventListener('click', () => this.addToBlocklist());
  },

  async render() {
    if (!this.container) return;

    if (this.activeTab === 'keywords') {
      this.renderKeywords();
    } else if (this.activeTab === 'negative') {
      this.renderNegativeKeywords();
    } else if (this.activeTab === 'blocklist') {
      this.renderBlocklist();
    }
  },

  _showStatus(msg, type = 'running') {
    const existing = document.getElementById('search-status-bar');
    if (existing) existing.remove();
    const bar = document.createElement('div');
    bar.id = 'search-status-bar';
    bar.className = `search-status-bar ${type}`;
    if (type === 'running') {
      bar.innerHTML = `<span class="spinner"></span> ${msg}`;
    } else if (type === 'done') {
      bar.innerHTML = `✅ ${msg}`;
    } else {
      bar.textContent = msg;
    }
    const toolbar = this.container?.querySelector('.toolbar');
    if (toolbar) {
      toolbar.parentNode.insertBefore(bar, toolbar.nextSibling);
    }
    if (this._statusTimeout) clearTimeout(this._statusTimeout);
    if (type === 'done') {
      this._statusTimeout = setTimeout(() => {
        bar.className = 'search-status-bar idle';
      }, 8000);
    }
  },

  async renderKeywords() {
    this.container.innerHTML = '<div class="loader">Loading keywords...</div>';
    try {
      const data = await API.get('/search/keywords');
      this.renderKeywordsTable(data.results || []);
    } catch (err) {
      this.container.innerHTML = `<div class="error">Failed: ${err.message}</div>`;
    }
  },

  renderKeywordsTable(keywords) {
    let html = `<div class="toolbar">
      <input type="text" id="new-keyword-input" placeholder="new keyword..." style="width:300px">
      <select id="new-keyword-category">
        <option value="themes_plugins">Themes & Plugins</option>
        <option value="automation">Automation</option>
        <option value="seo_tool">SEO Tool</option>
        <option value="migration">Migration</option>
      </select>
      <button id="add-keyword-btn">+ Add</button>
      <button onclick="KeywordsModule.runSearch()" style="margin-left:10px">🔍 Run All Due</button>
    </div>`;

    html += `<table class="data-table">
      <thead><tr>
        <th>Keyword</th><th>Category</th><th>Lang</th><th>Priority</th><th>Enabled</th><th>Last Run</th><th>Results</th><th>Actions</th>
      </tr></thead><tbody>`;

    for (const kw of keywords) {
      const isRunning = this.running.has(kw.id);
      html += `<tr class="${isRunning ? 'search-running' : ''}">
        <td>${kw.keyword}</td>
        <td>${kw.category || ''}</td>
        <td>${kw.language || 'en'}</td>
        <td><span class="badge ${kw.priority}">${kw.priority}</span></td>
        <td><input type="checkbox" ${kw.enabled ? 'checked' : ''} onchange="KeywordsModule.toggleEnable(${kw.id}, this.checked)" ${isRunning ? 'disabled' : ''}></td>
        <td>${kw.last_run_at ? new Date(kw.last_run_at).toLocaleString() : '—'}</td>
        <td>${kw.results_count || 0}</td>
        <td class="table-actions">
          ${
            isRunning
              ? `<span class="spinner" title="Searching..."></span>`
              : `<button onclick="KeywordsModule.runOne(${kw.id})" title="Run Now">▶️</button>`
          }
          <button onclick="KeywordsModule.deleteKeyword(${kw.id})" title="Delete" ${isRunning ? 'disabled' : ''}>🗑️</button>
        </td>
      </tr>`;
    }
    html += `</tbody></table>`;
    this.container.innerHTML = html;

    // Re-bind add button
    document.getElementById('add-keyword-btn')?.addEventListener('click', () => this.addKeyword());
  },

  async renderNegativeKeywords() {
    this.container.innerHTML = '<div class="loader">Loading...</div>';
    try {
      const data = await API.get('/search/negative');
      let html = `<div class="toolbar">
        <input type="text" id="new-negative-input" placeholder="negative keyword...">
        <button id="add-negative-btn">+ Add</button>
      </div>`;
      html += `<table class="data-table"><thead><tr><th>Keyword</th><th>Created</th><th>Actions</th></tr></thead><tbody>`;
      for (const nk of (data.results || [])) {
        html += `<tr>
          <td>${nk.keyword}</td>
          <td>${nk.created_at ? new Date(nk.created_at).toLocaleDateString() : '—'}</td>
          <td class="table-actions"><button onclick="KeywordsModule.deleteNegative(${nk.id})">🗑️</button></td>
        </tr>`;
      }
      html += `</tbody></table>`;
      this.container.innerHTML = html;
      document.getElementById('add-negative-btn')?.addEventListener('click', () => this.addNegativeKeyword());
    } catch (err) {
      this.container.innerHTML = `<div class="error">Failed: ${err.message}</div>`;
    }
  },

  async renderBlocklist() {
    this.container.innerHTML = '<div class="loader">Loading...</div>';
    try {
      const data = await API.get('/search/blocklist');
      let html = `<div class="toolbar">
        <input type="text" id="new-blocklist-input" placeholder="threads_user_id...">
        <input type="text" id="new-blocklist-username" placeholder="username (optional)">
        <button id="add-blocklist-btn">+ Add</button>
      </div>`;
      html += `<table class="data-table"><thead><tr><th>User ID</th><th>Username</th><th>Reason</th><th>Created</th><th>Actions</th></tr></thead><tbody>`;
      for (const e of (data.results || [])) {
        html += `<tr>
          <td>${e.threads_user_id}</td>
          <td>${e.username || '—'}</td>
          <td>${e.reason || '—'}</td>
          <td>${e.created_at ? new Date(e.created_at).toLocaleDateString() : '—'}</td>
          <td><button onclick="KeywordsModule.deleteBlocklist(${e.id})">🗑️</button></td>
        </tr>`;
      }
      html += `</tbody></table>`;
      this.container.innerHTML = html;
      document.getElementById('add-blocklist-btn')?.addEventListener('click', () => this.addToBlocklist());
    } catch (err) {
      this.container.innerHTML = `<div class="error">Failed: ${err.message}</div>`;
    }
  },

  async addKeyword() {
    const input = document.getElementById('new-keyword-input');
    const cat = document.getElementById('new-keyword-category');
    const keyword = input?.value?.trim();
    if (!keyword) { alert('Enter a keyword'); return; }
    try {
      await API.post('/search/keywords', { keyword, category: cat?.value || 'themes_plugins' });
      input.value = '';
      this.renderKeywords();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async addNegativeKeyword() {
    const input = document.getElementById('new-negative-input');
    const keyword = input?.value?.trim();
    if (!keyword) { alert('Enter a keyword'); return; }
    try {
      await API.post('/search/negative', { keyword });
      input.value = '';
      this.renderNegativeKeywords();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async addToBlocklist() {
    const userId = document.getElementById('new-blocklist-input')?.value?.trim();
    const username = document.getElementById('new-blocklist-username')?.value?.trim();
    if (!userId) { alert('Enter threads_user_id'); return; }
    try {
      await API.post('/search/blocklist', { threads_user_id: userId, username });
      document.getElementById('new-blocklist-input').value = '';
      if (document.getElementById('new-blocklist-username')) document.getElementById('new-blocklist-username').value = '';
      this.renderBlocklist();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async toggleEnable(id, enabled) {
    try {
      await API.patch(`/search/keywords/${id}`, { enabled });
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async runOne(id) {
    if (this.running.has(id)) return;
    this.running.add(id);
    this.renderKeywords();
    try {
      const resp = await API.post('/search/run', { keyword_id: id });
      this._showStatus(`Keyword search complete: ${resp.saved || 0} prospects saved`, 'done');
    } catch (err) {
      this._showStatus(`Search failed: ${err.message}`, 'idle');
    } finally {
      this.running.delete(id);
      this.renderKeywords();
    }
  },

  async runSearch() {
    this._showStatus('Running keyword search pipeline...', 'running');
    try {
      const resp = await API.post('/search/run', {});
      const summary = resp.summary || {};
      const total = Object.values(summary).reduce((a, b) => a + b, 0);
      this._showStatus(`Search complete: ${total} new prospects from ${Object.keys(summary).length} keywords`, 'done');
      this.renderKeywords();
    } catch (err) {
      this._showStatus(`Search failed: ${err.message}`, 'idle');
    }
  },

  async deleteKeyword(id) {
    if (!confirm('Delete this keyword?')) return;
    try {
      await API.delete(`/search/keywords/${id}`);
      this.renderKeywords();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async deleteNegative(id) {
    if (!confirm('Delete this negative keyword?')) return;
    try {
      await API.delete(`/search/negative/${id}`);
      this.renderNegativeKeywords();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async deleteBlocklist(id) {
    if (!confirm('Remove from blocklist?')) return;
    try {
      await API.delete(`/search/blocklist/${id}`);
      this.renderBlocklist();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  }
};
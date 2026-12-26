/**
 * Prospects module — list, filter, view details, manual reply.
 */
const ProspectsModule = {
  currentPage: 1,
  filters: { status: '', intent_level: '', score_min: '', search: '' },

  async init() {
    this.cacheElements();
    this.bindEvents();
    this.render();
  },

  cacheElements() {
    this.container = document.getElementById('prospects-container');
  },

  bindEvents() {
    document.getElementById('prospect-filter-status')?.addEventListener('change', (e) => {
      this.filters.status = e.target.value;
      this.currentPage = 1;
      this.render();
    });
    document.getElementById('prospect-filter-intent')?.addEventListener('change', (e) => {
      this.filters.intent_level = e.target.value;
      this.currentPage = 1;
      this.render();
    });
    document.getElementById('prospect-filter-search')?.addEventListener('input', Utils.debounce((e) => {
      this.filters.search = e.target.value;
      this.currentPage = 1;
      this.render();
    }, 400));
  },

  async render() {
    if (!this.container) return;
    this.container.innerHTML = '<div class="loader">Loading prospects...</div>';

    const params = new URLSearchParams({
      page: this.currentPage,
      page_size: 20,
      ...this.filters,
    });
    Object.keys(this.filters).forEach(k => { if (!params.get(k)) params.delete(k); });

    try {
      const data = await API.get(`/prospects/?${params}`);
      this.renderTable(data);
    } catch (err) {
      this.container.innerHTML = `<div class="error">Failed to load prospects: ${Utils.escapeHtml(err.message)}</div>`;
    }
  },

  renderTable(data) {
    if (!data.results || data.results.length === 0) {
      this.container.innerHTML = '<div class="empty-state">No prospects found. Keywords will discover them automatically.</div>';
      return;
    }

    const intentBadge = (level) => {
      const colors = { hot: '#f44336', warm: '#ff9800', cold: '#2196f3' };
      return `<span class="badge" style="background:${colors[level] || '#999'}">${Utils.escapeHtml(level || '?')}</span>`;
    };
    const statusLabel = (s) => s || 'new';

    let html = `<table class="data-table">
      <thead><tr>
        <th>ID</th><th>User</th><th>Score</th><th>Intent</th><th>Keyword</th><th>Post Preview</th><th>Status</th><th>Outreach</th><th>Actions</th>
      </tr></thead><tbody>`;

    for (const p of data.results) {
      const postPreview = (p.trigger_post_text || '').substring(0, 100);
      html += `<tr data-id="${p.id}">
        <td>${p.id}</td>
        <td><a href="https://threads.net/@${encodeURIComponent(p.username || '')}" target="_blank" rel="noopener noreferrer">@${Utils.escapeHtml(p.username || '?')}</a><br><small>${p.follower_count || 0} followers</small></td>
        <td><strong>${p.score}</strong></td>
        <td>${intentBadge(p.intent_level)}</td>
        <td><small>${Utils.escapeHtml(p.trigger_keyword)}<br>${Utils.escapeHtml(p.trigger_keyword_category)}</small></td>
        <td>${Utils.escapeHtml(postPreview)}...</td>
        <td>${Utils.escapeHtml(statusLabel(p.status))}</td>
        <td>${p.outreach_count || 0}x</td>
        <td class="table-actions">
          <button onclick="ProspectsModule.viewDetail(${p.id})" title="View">👁️</button>
          <button onclick="ProspectsModule.sendReply(${p.id})" title="Reply">📝</button>
          <button onclick="ProspectsModule.skipProspect(${p.id})" title="Skip">❌</button>
          <button onclick="ProspectsModule.ignoreProspect(${p.id})" title="Ignore">🚫</button>
        </td>
      </tr>`;
    }

    html += `</tbody></table>`;

    // Pagination
    const totalPages = Math.ceil(data.total / 20);
    html += `<div class="pagination">`;
    if (this.currentPage > 1) html += `<button onclick="ProspectsModule.goPage(${this.currentPage - 1})">◀️ Prev</button>`;
    html += `<span> Page ${this.currentPage} of ${totalPages || 1} (${data.total} total) </span>`;
    if (this.currentPage < totalPages) html += `<button onclick="ProspectsModule.goPage(${this.currentPage + 1})">Next ▶️</button>`;
    html += `</div>`;

    html += `<div class="export-section"><button onclick="ProspectsModule.exportCSV()">📥 Export CSV</button></div>`;

    this.container.innerHTML = html;
  },

  async viewDetail(id) {
    try {
      const data = await API.get(`/prospects/${id}`);
      const p = data.prospect;
      const breakdown = p.score_breakdown || {};
      const signals = Object.entries(breakdown).map(([k, v]) => `${k}: ${v}`).join(', ');

      let historyHtml = '';
      if (data.outreach_history && data.outreach_history.length > 0) {
        historyHtml = '<h4>Outreach History</h4><ul>';
        for (const oa of data.outreach_history) {
          historyHtml += `<li><strong>${oa.status}</strong> — "${(oa.reply_text || '').substring(0, 80)}..." ${oa.sent_at ? `(sent ${new Date(oa.sent_at).toLocaleDateString()})` : ''}</li>`;
        }
        historyHtml += '</ul>';
      }

      alert(
        `Prospect #${p.id}: @${p.username || '?'}\n` +
        `Score: ${p.score}/100 (${p.intent_level})\n` +
        `Bio: ${p.bio || '—'}\n` +
        `Trigger: "${p.trigger_keyword}" (${p.trigger_keyword_category})\n` +
        `Signals: ${signals}\n` +
        `Status: ${p.status} | Outreach: ${p.outreach_count}x\n\n` +
        `Post:\n"${p.trigger_post_text || ''}"\n\n` +
        `Outreach: ${data.outreach_history.length} attempts`
      );
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async sendReply(id) {
    const text = prompt('Enter your reply text (max 500 chars):');
    if (!text || text.trim().length === 0) return;
    if (text.length > 500) { alert('Max 500 characters'); return; }

    if (!confirm(`Send this reply to prospect #${id}?\n\n"${text}"`)) return;

    try {
      // Create outreach attempt via API
      const result = await API.post(`/outreach/send`, { prospect_id: id, reply_text: text.trim() });
      alert(`✅ Reply sent! Threads ID: ${result.threads_reply_id || 'unknown'}`);
      this.render();
    } catch (err) {
      alert(`❌ Failed: ${err.message}`);
    }
  },

  async skipProspect(id) {
    if (!confirm(`Skip prospect #${id}?`)) return;
    try {
      await API.patch(`/prospects/${id}/status`, { status: 'ignored' });
      this.render();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  async ignoreProspect(id) {
    if (!confirm(`Add user of prospect #${id} to blocklist and ignore?`)) return;
    try {
      await API.patch(`/prospects/${id}/status`, { status: 'ignored' });
      this.render();
    } catch (err) {
      alert(`Error: ${err.message}`);
    }
  },

  goPage(page) {
    this.currentPage = page;
    this.render();
  },

  async exportCSV() {
    const params = new URLSearchParams(this.filters);
    Object.keys(this.filters).forEach(k => { if (!params.get(k)) params.delete(k); });

    try {
      const blob = await API.download(`/prospects/export.csv?${params}`);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `prospects_${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert(`Export failed: ${err.message}`);
    }
  }
};
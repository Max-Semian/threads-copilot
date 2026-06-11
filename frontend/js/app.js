document.addEventListener('DOMContentLoaded', () => {
  function navigate() {
    const hash = location.hash.slice(1) || 'dashboard';
    document.querySelectorAll('.section').forEach(el => el.classList.add('hidden'));
    document.querySelectorAll('.nav-link').forEach(el => el.classList.remove('active'));
    const section = document.getElementById(`section-${hash}`);
    if (section) section.classList.remove('hidden');
    const link = document.querySelector(`.nav-link[data-section="${hash}"]`);
    if (link) link.classList.add('active');
    renderSection(hash);
  }

  window.addEventListener('hashchange', navigate);
  navigate();
});

function renderSection(name) {
  switch (name) {
    case 'dashboard': renderDashboard(); break;
    case 'posts': renderPosts(); break;
    case 'analytics': renderAnalytics(); break;
    case 'leads': renderLeads(); break;
    case 'ads': renderAds(); break;
    case 'reports': renderReports(); break;
  }
}

function loading(containerId) {
  const el = document.getElementById(containerId);
  if (el) el.innerHTML = '<div class="empty-state">⏳ Loading...</div>';
}
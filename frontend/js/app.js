document.addEventListener('DOMContentLoaded', () => {
  // Check auth
  if (!isLoggedIn()) {
    document.getElementById('login-screen').classList.remove('hidden');
    document.getElementById('app-root').classList.add('hidden');
    return;
  }
  document.getElementById('login-screen').classList.add('hidden');
  document.getElementById('app-root').classList.remove('hidden');
  initApp();
});

async function doLogin() {
  const password = document.getElementById('login-password').value;
  const errorEl = document.getElementById('login-error');
  errorEl.textContent = '';
  if (!password) { errorEl.textContent = 'Enter password'; return; }
  try {
    const data = await api('/auth/login', {
      method: 'POST',
      body: { password },
    });
    setToken(data.token);
    document.getElementById('login-screen').classList.add('hidden');
    document.getElementById('app-root').classList.remove('hidden');
    initApp();
  } catch (e) {
    errorEl.textContent = e.message || 'Login failed';
  }
}

function initApp() {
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
}

function renderSection(name) {
  switch (name) {
    case 'dashboard': renderDashboard(); break;
    case 'posts': renderPosts(); break;
    case 'analytics': renderAnalytics(); break;
    case 'leads': renderLeads(); break;
    case 'ads': renderAds(); break;
    case 'reports': renderReports(); break;
    case 'prospects': ProspectsModule.init(); break;
    case 'keywords': KeywordsModule.init(); break;
  }
}

function loading(containerId) {
  const el = document.getElementById(containerId);
  if (el) el.innerHTML = '<div class="empty-state">⏳ Loading...</div>';
}
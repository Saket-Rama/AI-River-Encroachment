/* Shared REST API fetch wrapper, CSRF token handling, and navbar logout helper */

window.RiverWatchAPI = (() => {
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  }

  async function request(url, options = {}) {
    const headers = Object.assign({}, options.headers || {});
    const method = (options.method || 'GET').toUpperCase();
    if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
      headers['X-CSRFToken'] = getCsrfToken();
    }
    const resp = await fetch(url, Object.assign({}, options, { headers, credentials: 'same-origin' }));
    const contentType = resp.headers.get('content-type') || '';
    const data = contentType.includes('application/json') ? await resp.json() : await resp.text();
    if (!resp.ok) {
      const msg = (data && data.error) ? data.error : `Request failed (${resp.status})`;
      throw new Error(msg);
    }
    return data;
  }

  function escapeHtml(value) {
    return String(value ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function formatDate(isoOrStr) {
    if (!isoOrStr) return 'N/A';
    const d = new Date(isoOrStr);
    return Number.isNaN(d.getTime()) ? String(isoOrStr) : d.toLocaleString();
  }

  document.addEventListener('DOMContentLoaded', () => {
    const navToggle = document.getElementById('navToggleBtn');
    const navLinks = document.getElementById('navLinksMenu');
    if (navToggle && navLinks) {
      navToggle.addEventListener('click', () => {
        navLinks.classList.toggle('is-open');
      });
    }

    const logoutBtn = document.getElementById('logoutBtn');
    if (logoutBtn) {
      logoutBtn.addEventListener('click', async () => {
        logoutBtn.disabled = true;
        try {
          await request('/api/auth/logout', { method: 'POST' });
        } finally {
          window.location.href = '/login';
        }
      });
    }
  });

  return { request, escapeHtml, formatDate };
})();

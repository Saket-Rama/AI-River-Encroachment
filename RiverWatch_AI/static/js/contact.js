/* Contact Page: Authority directory search and escalation form submission */

document.addEventListener('DOMContentLoaded', () => {
  const authoritiesList = document.getElementById('authoritiesList');
  const searchInput = document.getElementById('authoritySearch');
  const contactForm = document.getElementById('contactForm');
  const feedback = document.getElementById('contactFeedback');
  const submitBtn = document.getElementById('contactSubmitBtn');

  let allAuthorities = [];

  function renderAuthorities(items) {
    if (!items.length) {
      authoritiesList.innerHTML = '<div class="text-14 text-secondary">No matching authority units found.</div>';
      return;
    }
    authoritiesList.innerHTML = items.map((a) => `
      <div class="card" style="padding:16px;">
        <div class="fw-600 text-16">${RiverWatchAPI.escapeHtml(a.division)}</div>
        <div class="text-12 text-secondary mt-4">${RiverWatchAPI.escapeHtml(a.jurisdiction)} • ${RiverWatchAPI.escapeHtml(a.officer)}</div>
        <div class="mt-8 text-14">
          <span><strong>Phone:</strong> ${RiverWatchAPI.escapeHtml(a.phone)}</span> &nbsp;|&nbsp;
          <span><strong>Email:</strong> ${RiverWatchAPI.escapeHtml(a.email)}</span>
        </div>
      </div>
    `).join('');
  }

  async function loadAuthorities() {
    try {
      const data = await RiverWatchAPI.request('/api/contact/authorities');
      allAuthorities = data.authorities || [];
      renderAuthorities(allAuthorities);
    } catch (err) {
      authoritiesList.innerHTML = `<div class="alert alert--error">${RiverWatchAPI.escapeHtml(err.message)}</div>`;
    }
  }

  searchInput.addEventListener('input', () => {
    const q = searchInput.value.trim().toLowerCase();
    const filtered = allAuthorities.filter((a) =>
      `${a.division} ${a.jurisdiction} ${a.officer}`.toLowerCase().includes(q)
    );
    renderAuthorities(filtered);
  });

  contactForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    feedback.classList.add('hidden');
    submitBtn.disabled = true;

    const payload = {
      sender_name: document.getElementById('senderName').value.trim(),
      sender_email: document.getElementById('senderEmail').value.trim(),
      department_or_district: document.getElementById('deptDistrict').value.trim(),
      urgency: document.getElementById('urgencySelect').value,
      subject: document.getElementById('subjectInput').value.trim(),
      message: document.getElementById('messageInput').value.trim(),
    };

    try {
      const res = await RiverWatchAPI.request('/api/contact/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      feedback.className = 'alert alert--success mb-16';
      feedback.textContent = `${res.message} Reference Ticket: ${res.ticket_id}`;
      feedback.classList.remove('hidden');
      contactForm.reset();
    } catch (err) {
      feedback.className = 'alert alert--error mb-16';
      feedback.textContent = err.message || 'Unable to submit inquiry.';
      feedback.classList.remove('hidden');
    } finally {
      submitBtn.disabled = false;
    }
  });

  loadAuthorities();
});

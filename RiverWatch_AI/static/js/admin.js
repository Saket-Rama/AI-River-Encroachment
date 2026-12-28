/* Administrator Console: User provisioning, role/status management, audit logs & records */

document.addEventListener('DOMContentLoaded', () => {
  const adminAlert = document.getElementById('adminAlert');
  const usersBody = document.getElementById('adminUsersBody');
  const logsBody = document.getElementById('adminLogsBody');
  const analysesBody = document.getElementById('adminAnalysesBody');
  const modal = document.getElementById('createUserModal');
  const openModalBtn = document.getElementById('openCreateUserBtn');
  const closeModalBtn = document.getElementById('closeModalBtn');
  const createForm = document.getElementById('createUserForm');
  const modalErrorBox = document.getElementById('modalErrorBox');

  function showAlert(msg, type = 'success') {
    adminAlert.className = `alert alert--${type} mb-24`;
    adminAlert.textContent = msg;
    adminAlert.classList.remove('hidden');
  }

  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('is-active'));
      btn.classList.add('is-active');
      ['usersTab', 'logsTab', 'analysesTab'].forEach((id) => {
        document.getElementById(id).classList.toggle('hidden', id !== btn.dataset.tab);
      });
    });
  });

  openModalBtn.addEventListener('click', () => {
    modalErrorBox.classList.add('hidden');
    modal.classList.remove('hidden');
  });
  closeModalBtn.addEventListener('click', () => modal.classList.add('hidden'));

  async function loadUsers() {
    const data = await RiverWatchAPI.request('/api/admin/users');
    const users = data.users || [];
    usersBody.innerHTML = users.map((u) => {
      const isActive = u.account_status === 'Active';
      const nextStatus = isActive ? 'Deactivated' : 'Active';
      const nextRole = u.role === 'Administrator' ? 'Government Employee' : 'Administrator';
      return `
        <tr>
          <td class="fw-600">${RiverWatchAPI.escapeHtml(u.employee_id)}</td>
          <td>${RiverWatchAPI.escapeHtml(u.full_name)}</td>
          <td>${RiverWatchAPI.escapeHtml(u.email)}</td>
          <td>${RiverWatchAPI.escapeHtml(u.department)}</td>
          <td><span class="badge ${u.role === 'Administrator' ? 'badge--primary' : 'badge--secondary'}">${RiverWatchAPI.escapeHtml(u.role)}</span></td>
          <td><span class="badge ${isActive ? 'badge--success' : 'badge--error'}">${RiverWatchAPI.escapeHtml(u.account_status)}</span></td>
          <td style="display:flex; gap:8px; flex-wrap:wrap;">
            <button type="button" class="btn btn--secondary btn--sm js-toggle-role" data-id="${u.user_id}" data-role="${nextRole}">
              Make ${nextRole === 'Administrator' ? 'Admin' : 'Employee'}
            </button>
            <button type="button" class="btn ${isActive ? 'btn--danger-outline' : 'btn--teal'} btn--sm js-toggle-status" data-id="${u.user_id}" data-status="${nextStatus}">
              ${isActive ? 'Deactivate' : 'Activate'}
            </button>
          </td>
        </tr>
      `;
    }).join('');

    usersBody.querySelectorAll('.js-toggle-role').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await RiverWatchAPI.request(`/api/admin/users/${btn.dataset.id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ role: btn.dataset.role }),
          });
          showAlert('User role updated.');
          await Promise.all([loadUsers(), loadLogs()]);
        } catch (err) {
          showAlert(err.message, 'error');
        }
      });
    });

    usersBody.querySelectorAll('.js-toggle-status').forEach((btn) => {
      btn.addEventListener('click', async () => {
        try {
          await RiverWatchAPI.request(`/api/admin/users/${btn.dataset.id}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ account_status: btn.dataset.status }),
          });
          showAlert(`Account status updated to ${btn.dataset.status}.`);
          await Promise.all([loadUsers(), loadLogs()]);
        } catch (err) {
          showAlert(err.message, 'error');
        }
      });
    });
  }

  async function loadLogs() {
    const data = await RiverWatchAPI.request('/api/admin/logs');
    const logs = data.logs || [];
    logsBody.innerHTML = logs.map((l) => `
      <tr>
        <td>#${l.log_id}</td>
        <td>${RiverWatchAPI.escapeHtml(l.full_name)} <span class="text-12 text-secondary">(${RiverWatchAPI.escapeHtml(l.employee_id)})</span></td>
        <td>${RiverWatchAPI.escapeHtml(l.role)}</td>
        <td>${RiverWatchAPI.escapeHtml(l.action)}</td>
        <td>${RiverWatchAPI.escapeHtml(RiverWatchAPI.formatDate(l.timestamp))}</td>
      </tr>
    `).join('');
  }

  async function loadAnalyses() {
    const data = await RiverWatchAPI.request('/api/admin/analyses');
    const records = data.records || [];
    if (!records.length) {
      analysesBody.innerHTML = '<tr><td colspan="8" class="text-secondary">No analyses recorded yet.</td></tr>';
      return;
    }
    analysesBody.innerHTML = records.map((r) => `
      <tr>
        <td class="fw-600">RW-${r.analysis_id}</td>
        <td>${RiverWatchAPI.escapeHtml(r.locality)}</td>
        <td>${RiverWatchAPI.escapeHtml(r.analyst_name)}</td>
        <td>${RiverWatchAPI.escapeHtml(r.department)}</td>
        <td>${RiverWatchAPI.escapeHtml(RiverWatchAPI.formatDate(r.analysis_date))}</td>
        <td><span class="badge badge--secondary">${RiverWatchAPI.escapeHtml(r.analysis_status)}</span></td>
        <td><span class="badge badge--warning">${RiverWatchAPI.escapeHtml(r.verification_status)}</span></td>
        <td><a href="/results/${r.analysis_id}" class="btn btn--secondary btn--sm">Inspect</a></td>
      </tr>
    `).join('');
  }

  createForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    modalErrorBox.classList.add('hidden');
    const payload = {
      employee_id: document.getElementById('newEmpId').value.trim(),
      role: document.getElementById('newRole').value,
      full_name: document.getElementById('newFullName').value.trim(),
      email: document.getElementById('newEmail').value.trim(),
      department: document.getElementById('newDepartment').value.trim(),
      password: document.getElementById('newPassword').value,
    };

    try {
      await RiverWatchAPI.request('/api/admin/users', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      modal.classList.add('hidden');
      createForm.reset();
      showAlert(`Provisioned employee account ${payload.employee_id}.`);
      await Promise.all([loadUsers(), loadLogs()]);
    } catch (err) {
      modalErrorBox.textContent = err.message || 'Unable to provision account.';
      modalErrorBox.classList.remove('hidden');
    }
  });

  Promise.all([loadUsers(), loadLogs(), loadAnalyses()]).catch((err) => {
    showAlert(err.message || 'Failed to load admin console.', 'error');
  });
});

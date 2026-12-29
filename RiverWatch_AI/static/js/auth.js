/* Authentication page: Sign In & Create Account tabs, password toggles, and REST auth */

document.addEventListener('DOMContentLoaded', () => {
  const loginForm = document.getElementById('loginForm');
  const registerForm = document.getElementById('registerForm');
  const errorBox = document.getElementById('authErrorBox');
  const authHeading = document.getElementById('authHeading');

  const tabSignInBtn = document.getElementById('tabSignInBtn');
  const tabRegisterBtn = document.getElementById('tabRegisterBtn');

  function showError(msg) {
    errorBox.textContent = msg;
    errorBox.classList.remove('hidden');
  }

  function clearError() {
    errorBox.textContent = '';
    errorBox.classList.add('hidden');
  }

  function switchMode(mode) {
    clearError();
    const isRegister = mode === 'register';
    tabSignInBtn.classList.toggle('is-active', !isRegister);
    tabRegisterBtn.classList.toggle('is-active', isRegister);
    loginForm.classList.toggle('hidden', isRegister);
    registerForm.classList.toggle('hidden', !isRegister);
    authHeading.textContent = isRegister ? 'Create Account' : 'Sign In to RiverWatch AI';
  }

  if (tabSignInBtn && tabRegisterBtn) {
    tabSignInBtn.addEventListener('click', () => switchMode('login'));
    tabRegisterBtn.addEventListener('click', () => switchMode('register'));
  }

  function bindPasswordToggle(btnId, inputId) {
    const btn = document.getElementById(btnId);
    const input = document.getElementById(inputId);
    if (!btn || !input) return;
    btn.addEventListener('click', () => {
      const isHidden = input.type === 'password';
      input.type = isHidden ? 'text' : 'password';
      btn.textContent = isHidden ? 'Hide' : 'Show';
      btn.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
    });
  }

  bindPasswordToggle('togglePasswordBtn', 'password');
  bindPasswordToggle('toggleRegPasswordBtn', 'regPassword');

  if (loginForm) {
    loginForm.addEventListener('submit', async (evt) => {
      evt.preventDefault();
      clearError();

      const identifier = document.getElementById('identifier').value.trim();
      const password = document.getElementById('password').value;
      const rememberCheckbox = document.getElementById('rememberMe');
      const submitBtn = document.getElementById('loginSubmitBtn');

      if (!identifier || !password) {
        showError('Please enter both your Email / Employee ID and password.');
        return;
      }

      submitBtn.disabled = true;
      submitBtn.textContent = 'Signing In...';

      try {
        await RiverWatchAPI.request('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            identifier,
            password,
            remember_me: Boolean(rememberCheckbox && rememberCheckbox.checked),
          }),
        });
        const nextUrl = loginForm.dataset.next || '/analysis';
        window.location.href = nextUrl.startsWith('/') ? nextUrl : '/analysis';
      } catch (err) {
        showError(err.message || 'Authentication failed.');
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Sign In to Console';
      }
    });
  }

  if (registerForm) {
    registerForm.addEventListener('submit', async (evt) => {
      evt.preventDefault();
      clearError();

      const fullName = document.getElementById('regFullName').value.trim();
      const email = document.getElementById('regEmail').value.trim();
      const employeeId = document.getElementById('regEmpId').value.trim();
      const department = document.getElementById('regDept').value.trim();
      const password = document.getElementById('regPassword').value;
      const confirmPassword = document.getElementById('regConfirmPassword').value;
      const submitBtn = document.getElementById('registerSubmitBtn');

      if (!fullName || !email || !password) {
        showError('Full name, email address, and password are required.');
        return;
      }
      if (password.length < 8) {
        showError('Password must be at least 8 characters long.');
        return;
      }
      if (password !== confirmPassword) {
        showError('Passwords do not match.');
        return;
      }

      submitBtn.disabled = true;
      submitBtn.textContent = 'Creating Account...';

      try {
        await RiverWatchAPI.request('/api/auth/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            full_name: fullName,
            email,
            employee_id: employeeId,
            department,
            password,
          }),
        });
        const nextUrl = registerForm.dataset.next || '/analysis';
        window.location.href = nextUrl.startsWith('/') ? nextUrl : '/analysis';
      } catch (err) {
        showError(err.message || 'Could not create account.');
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Create Account & Sign In';
      }
    });
  }
});

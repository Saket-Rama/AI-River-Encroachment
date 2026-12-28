/* Login page interaction: show/hide password and REST authentication */

document.addEventListener('DOMContentLoaded', () => {
  const form = document.getElementById('loginForm');
  const identifierInput = document.getElementById('identifier');
  const passwordInput = document.getElementById('password');
  const toggleBtn = document.getElementById('togglePasswordBtn');
  const rememberCheckbox = document.getElementById('rememberMe');
  const errorBox = document.getElementById('loginErrorBox');
  const submitBtn = document.getElementById('loginSubmitBtn');

  if (toggleBtn && passwordInput) {
    toggleBtn.addEventListener('click', () => {
      const isHidden = passwordInput.type === 'password';
      passwordInput.type = isHidden ? 'text' : 'password';
      toggleBtn.textContent = isHidden ? 'Hide' : 'Show';
      toggleBtn.setAttribute('aria-label', isHidden ? 'Hide password' : 'Show password');
    });
  }

  if (form) {
    form.addEventListener('submit', async (evt) => {
      evt.preventDefault();
      errorBox.classList.add('hidden');
      errorBox.textContent = '';

      const identifier = identifierInput.value.trim();
      const password = passwordInput.value;
      if (!identifier || !password) {
        errorBox.textContent = 'Please enter both your Official Email / Employee ID and password.';
        errorBox.classList.remove('hidden');
        return;
      }

      submitBtn.disabled = true;
      submitBtn.textContent = 'Verifying Credentials...';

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
        const nextUrl = form.dataset.next || '/analysis';
        window.location.href = nextUrl.startsWith('/') ? nextUrl : '/analysis';
      } catch (err) {
        errorBox.textContent = err.message || 'Authentication failed.';
        errorBox.classList.remove('hidden');
      } finally {
        submitBtn.disabled = false;
        submitBtn.textContent = 'Sign In to Console';
      }
    });
  }
});

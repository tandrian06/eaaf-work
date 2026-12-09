let csrfToken = '';
let homeGeneration=0;
async function loadHome() {
  const generation=++homeGeneration;window.HomeDashboard?.clear();
  try {
    const response = await fetch('/auth/me', { cache: 'no-store' });
    if (response.status === 401) { window.location.assign('/auth/login?return_to=%2F'); return; }
    if (!response.ok) throw new Error();
    const identity = await response.json();
    if(generation!==homeGeneration)return;
    if (identity.mode === 'oidc') {
      csrfToken = identity.csrf_token;
      document.querySelector('#account-control').hidden = false;
      document.querySelector('#account-name').textContent = identity.user.display_name;
      for (const card of document.querySelectorAll('.application-card')) card.hidden = !identity.departments.includes(card.dataset.space);
    }
    for (const group of document.querySelectorAll('.home-app-group')) {const visible=[...group.querySelectorAll('.application-card')].some(card=>!card.hidden);group.hidden=!visible;group.querySelector('.home-apps').hidden=!visible;}
    document.querySelector('#home-error').hidden=true;
    await window.HomeDashboard?.load(identity);
  } catch { if(generation!==homeGeneration)return;const error = document.querySelector('#home-error'); error.textContent = 'Your applications could not be loaded. Please reload the page.'; error.hidden = false; }
}
document.querySelector('#sign-out').addEventListener('click', async () => {
  window.HomeDashboard?.clear();
  try {
    const response = await fetch('/auth/logout', { method: 'POST', headers: { 'X-CSRF-Token': csrfToken } });
    if (!response.ok) throw new Error();
    const result = await response.json();
    const channel = window.BroadcastChannel ? new BroadcastChannel('eaaf-work-auth') : null;
    channel?.postMessage('signed-out'); channel?.close();
    window.location.assign(result.logout_url);
  } catch { window.location.assign('/auth/signed-out'); }
});
window.addEventListener('pageshow', (event) => { if (event.persisted) window.location.reload(); });
document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') loadHome(); });
loadHome();

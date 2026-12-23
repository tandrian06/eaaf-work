(() => {
  const translate = text => window.WorkLanguage?.t?.(text) || text;
  const version = document.querySelector('#app-version');
  const status = document.querySelector('#update-status');
  const check = document.querySelector('#check-update');
  const apply = document.querySelector('#apply-update');
  let waiting;
  let applying = false;
  const showStatus = text => { status.dataset.i18n = text; status.textContent = translate(text); };
  fetch('/api/app-version', {cache: 'no-store'}).then(response => {
    if (!response.ok) throw new Error();
    return response.json();
  }).then(data => { version.dataset.version = data.version; version.textContent = translate('App version') + ' ' + data.version; })
    .catch(() => { version.textContent = translate('Unable to load version.'); });
  window.addEventListener('work-language-change', () => {
    if (version.dataset.version) version.textContent = translate('App version') + ' ' + version.dataset.version;
  });
  const showWaiting = registration => {
    waiting = registration.waiting;
    apply.hidden = !waiting;
    if (waiting) showStatus('An update is ready to install.');
    else showStatus('You are using the latest available version.');
  };
  check.addEventListener('click', async () => {
    check.disabled = true;
    showStatus('Checking for updates…');
    try {
      if (!('serviceWorker' in navigator) || !window.isSecureContext) throw new Error();
      const registration = await navigator.serviceWorker.register('/sw.js');
      await registration.update();
      const installing = registration.installing;
      if (installing && installing.state !== 'installed' && installing.state !== 'redundant') {
        await new Promise((resolve, reject) => {
          const timeout = setTimeout(() => reject(new Error()), 30000);
          const changed = () => {
            if (['installed', 'activated', 'redundant'].includes(installing.state)) {
              clearTimeout(timeout);
              installing.removeEventListener('statechange', changed);
              installing.state === 'redundant' ? reject(new Error()) : resolve();
            }
          };
          installing.addEventListener('statechange', changed);
          changed();
        });
      }
      showWaiting(registration);
    } catch { showStatus('Unable to check for updates.'); }
    finally { check.disabled = false; }
  });
  apply.addEventListener('click', () => {
    if (!waiting) return;
    applying = true;
    apply.disabled = true;
    navigator.serviceWorker.addEventListener('controllerchange', () => {
      if (applying) location.reload();
    }, {once: true});
    waiting.postMessage('ACTIVATE_UPDATE');
  });
})();

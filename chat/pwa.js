(() => {
  const target = document.querySelector('.header-actions, .home-header');
  if (!target) return;
  const link = document.createElement('a');
  link.href = '/settings';
  link.className = 'text-button';
  link.dataset.i18n = 'App settings';
  link.textContent = window.WorkLanguage?.t?.('App settings') || 'App settings';
  if (location.pathname !== '/settings') target.append(link);
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  navigator.serviceWorker.register('/sw.js').catch(() => {});
  let promptEvent;
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'text-button';
  button.hidden = window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  button.dataset.i18n = 'Install Everyday';
  button.textContent = window.WorkLanguage?.t?.('Install Everyday') || 'Install Everyday';
  if (location.pathname === '/settings') (document.querySelector('#install-action') || target).append(button);
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault();
    promptEvent = event;
  });
  window.addEventListener('appinstalled', () => { promptEvent = null; button.hidden = true; });
  button.addEventListener('click', async () => {
    if (!promptEvent) {
      const french = window.WorkLanguage?.language === 'fr';
      window.alert(french
        ? 'Sur iPhone ou iPad, ouvrez le menu Partager dans Safari puis Ajouter à l’écran d’accueil. Sur Android ou ordinateur, utilisez le menu Installer l’application de votre navigateur.'
        : 'On iPhone or iPad, open Safari’s Share menu and choose Add to Home Screen. On Android or desktop, use your browser’s Install app menu.');
      return;
    }
    const current = promptEvent;
    promptEvent = null;
    await current.prompt();
  });
})();

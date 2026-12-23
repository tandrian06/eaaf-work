/* Shared, progressively enhanced navigation. Existing links remain the source of truth. */
(() => {
  'use strict';
  if (document.body.classList.contains('offline-page')) return;
  const paths = {
    home:'<path d="m3 10 9-7 9 7v10h-6v-6H9v6H3z"/>',
    settings:'<circle cx="12" cy="12" r="3"/><path d="m9 3-.6 2.4-2 .9L4.2 5 2 9l2 1.6v2.8L2 15l2.2 4 2.2-1.3 2 .9L9 21h5l.6-2.4 2-.9 2.2 1.3 2.2-4-2-1.6v-2.8L21 9l-2.2-4-2.2 1.3-2-.9L14 3z"/>',
    sliders:'<path d="M4 7h9m4 0h3M4 17h3m4 0h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    profile:'<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
    menu:'<path d="M3 6h18M3 12h18M3 18h18"/>',
    close:'<path d="m6 6 12 12M18 6 6 18"/>',
    general:'<path d="m12 2 2.4 7.6L22 12l-7.6 2.4L12 22l-2.4-7.6L2 12l7.6-2.4z"/>',
    tasks:'<rect x="4" y="4" width="16" height="16" rx="3"/><path d="m8 12 3 3 5-6"/>',
    groceries:'<path d="M3 4h3l3 12h10l2-9H7M10 20h.1M18 20h.1"/><circle cx="10" cy="20" r="1"/><circle cx="18" cy="20" r="1"/>',
    expenses:'<rect x="3" y="5" width="18" height="15" rx="3"/><path d="M3 9h18m-5 5h3"/>',
    rentals:'<path d="m3 10 9-7 9 7M5 9v12h14V9M9 21v-8h6v8"/>',
    employees:'<circle cx="9" cy="8" r="3"/><path d="M2 20v-2a7 7 0 0 1 14 0v2m1-15a3 3 0 0 1 0 6m2 3a6 6 0 0 1 3 5v1"/>'
  };
  function icon(name) {
    const node = document.createElementNS('http://www.w3.org/2000/svg','svg');
    node.setAttribute('viewBox','0 0 24 24');
    node.setAttribute('class','everyday-icon');
    node.setAttribute('aria-hidden','true');
    node.innerHTML = paths[name] || '';
    return node;
  }
  const labels = {home:['Home','Accueil'],settings:['Settings','Paramètres'],profile:['My profile','Mon profil'],menu:['Open menu','Ouvrir le menu'],close:['Close menu','Fermer le menu']};
  const labelled = [];
  function label(node, key) { labelled.push([node,key]); }
  function translateLabels() {
    const fr = (window.WorkLanguage?.language || document.documentElement.lang) === 'fr';
    for (const [node,key] of labelled) {
      node.setAttribute('aria-label',labels[key][fr ? 1 : 0]);
      node.title = labels[key][fr ? 1 : 0];
    }
  }
  const routeIcon = href => ({
    general:'general',tasks:'tasks',groceries:'groceries',expenses:'expenses',
    rentals:'rentals',employees:'employees'
  })[href.split('/').pop()];
  for (const symbol of document.querySelectorAll('.app-symbol')) {
    const name = routeIcon(symbol.closest('a')?.getAttribute('href') || '');
    if (name) {symbol.replaceChildren(icon(name));symbol.setAttribute('aria-hidden','true');}
  }
  for (const link of document.querySelectorAll('.home-link')) {
    for (const child of [...link.childNodes]) if (child.nodeType === Node.TEXT_NODE) child.remove();
    const text = link.querySelector('[data-i18n]');
    if (text) {text.dataset.i18n = 'Home';text.textContent = window.WorkLanguage?.t('Home') || 'Home';}
    link.prepend(icon('home'));
  }
  for (const link of document.querySelectorAll('a[href="/profile"]')) link.prepend(icon('profile'));
  for (const link of document.querySelectorAll('a[href="/settings"].text-button')) {
    const text = document.createElement('span');
    text.dataset.i18n = 'App settings';
    text.textContent = window.WorkLanguage?.t('App settings') || 'App settings';
    delete link.dataset.i18n;
    link.replaceChildren(icon('settings'),text);
  }
  for (const summary of document.querySelectorAll('.settings-popover > summary')) {
    const text = document.createElement('span');
    text.dataset.i18n = 'Assistant settings';text.textContent = window.WorkLanguage?.t('Assistant settings') || 'Assistant settings';
    delete summary.dataset.i18n;summary.replaceChildren(icon('sliders'),text);
  }
  const sidebar = document.querySelector('.workspace > .sidebar');
  const bar = document.createElement('nav');
  bar.className = 'everyday-mobile-bar';
  bar.setAttribute('aria-label','Everyday');
  const brand = document.createElement('a');
  brand.className = 'brand';brand.href = '/';
  const mark = document.createElement('span');mark.className = 'brand-mark';mark.textContent = 'E';
  const name = document.createElement('span');name.textContent = 'Everyday';
  brand.append(mark,name);bar.append(brand);
  function tool(key, href) {
    const node = document.createElement(href ? 'a' : 'button');
    node.className = 'everyday-tool';
    if (href) {node.href = href;if (location.pathname === href) node.setAttribute('aria-current','page');}
    else node.type = 'button';
    node.append(icon(key));label(node,key);return node;
  }
  bar.append(tool('home','/'),tool('settings','/settings'),tool('profile','/profile'));
  if (sidebar) {
    const open = tool('menu');
    open.setAttribute('aria-expanded','false');
    bar.prepend(open);
    const close = document.createElement('button');
    close.type = 'button';close.className = 'everyday-drawer-close';
    close.append(icon('close'));label(close,'close');sidebar.append(close);
    const backdrop = document.createElement('button');
    backdrop.type = 'button';backdrop.className = 'everyday-backdrop';
    backdrop.tabIndex = -1;backdrop.setAttribute('aria-hidden','true');document.body.append(backdrop);
    const mobile = matchMedia('(max-width:760px)');
    function setOpen(value, restore = true) {
      document.body.classList.toggle('everyday-menu-open',value);
      open.setAttribute('aria-expanded',String(value));
      sidebar.inert = mobile.matches && !value;
      if (value) close.focus(); else if (restore && mobile.matches) open.focus();
    }
    open.addEventListener('click',() => setOpen(true));
    close.addEventListener('click',() => setOpen(false));
    backdrop.addEventListener('click',() => setOpen(false));
    document.addEventListener('keydown',event => {
      if (!document.body.classList.contains('everyday-menu-open')) return;
      if (event.key === 'Escape') {event.preventDefault();setOpen(false);}
      if (event.key === 'Tab') {
        const items = [...sidebar.querySelectorAll('a[href],button:not([disabled]),summary')].filter(el => el.getClientRects().length && !el.closest('[hidden]'));
        if (!items.length) return;
        if (event.shiftKey && document.activeElement === items[0]) {event.preventDefault();items.at(-1).focus();}
        else if (!event.shiftKey && document.activeElement === items.at(-1)) {event.preventDefault();items[0].focus();}
      }
    });
    mobile.addEventListener('change',() => setOpen(false,false));
    setOpen(false,false);
  }
  document.body.prepend(bar);
  // Keep the language selector in the compact bar on phones and in its
  // original header on larger screens. Moving it preserves its event handlers.
  const language = document.querySelector('.language-choice');
  if (language) {
    const position = document.createComment('language selector');
    language.before(position);
    const mobile = matchMedia('(max-width:760px)');
    const placeLanguage = () => {
      if (mobile.matches) bar.append(language);
      else position.after(language);
    };
    mobile.addEventListener('change',placeLanguage);
    placeLanguage();
  }
  translateLabels();
  window.addEventListener('work-language-change',translateLabels);
})();

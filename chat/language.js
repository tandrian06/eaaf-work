/* UI preference only: never translate user data or persist conversations here. */
(() => {
  const key = 'eaaf-work-language';
  let language = 'en';
  try { const saved = localStorage.getItem(key); if (['en', 'fr'].includes(saved)) language = saved; } catch {}
  const messages = {
    'Install Everyday': 'Installer Everyday',
    'App settings': 'Paramètres de l’application', 'Assistant settings': 'Paramètres de l’assistant', 'Back to home': 'Retour à l’accueil',
    'Application updates': 'Mises à jour de l’application',
    'Check for a newer version and install it when available.': 'Recherchez une nouvelle version et installez-la lorsqu’elle est disponible.',
    'Download and install update': 'Télécharger et installer la mise à jour',
    'An update is ready to install.': 'Une mise à jour est prête à être installée.',
    'You are using the latest available version.': 'Vous utilisez la dernière version disponible.',
    'Unable to load version.': 'Impossible de charger la version.',
    'Add Everyday to your device for quick access.': 'Ajoutez Everyday à votre appareil pour y accéder rapidement.',
    'About Everyday': 'À propos d’Everyday', 'App version': 'Version de l’application',
    'Check for updates': 'Rechercher une mise à jour', 'Close': 'Fermer',
    'Checking for updates…': 'Recherche de mise à jour…',
    'Check complete. Updates apply automatically.': 'Vérification terminée. Les mises à jour sont appliquées automatiquement.',
    'Unable to check for updates.': 'Impossible de rechercher une mise à jour.',
    'Home': 'Accueil', 'My assistant': 'Mon assistant', 'My Tasks': 'Mes tâches',
    'My Groceries': 'Mes courses', 'My Expenses': 'Mes dépenses', 'My Rentals': 'Mes locations',
    'My Employees': 'Mes employés', 'Everyday': 'Au quotidien', 'Management': 'Gestion',
    'My applications': 'Mes applications', 'My profile': 'Mon profil', 'Sign out': 'Se déconnecter',
    'Your workspace': 'Votre espace', 'Your everyday workspace': 'Votre espace du quotidien',
    'Your day, at a glance.': 'Votre journée, en un coup d’œil.',
    'What needs your attention, across your personal and shared spaces.': 'Vos priorités dans vos espaces personnels et partagés.',
    'All your accessible spaces, without changing their sharing permissions.': 'Tous vos espaces accessibles, avec leurs droits de partage habituels.',
    'Refresh overview': 'Actualiser', 'What needs doing': 'Les tâches à faire', '+ Add a task': '+ Ajouter une tâche',
    'Show': 'Afficher', 'Today': 'Aujourd’hui', 'This week': 'Cette semaine', 'Task space': 'Espace de tâches',
    'All my task spaces': 'Tous mes espaces de tâches', 'Without a due date': 'Sans échéance',
    'Open My Tasks →': 'Ouvrir Mes tâches →', 'Across your applications': 'Dans vos applications',
    'Plan your day and simplify personal and family life.': 'Organisez votre journée et simplifiez la vie personnelle et familiale.',
    'Capture tasks, set dates and follow them through.': 'Notez vos tâches, fixez leurs échéances et suivez leur avancement.',
    'Note products quickly and mark them bought.': 'Notez vos courses et cochez les produits achetés.',
    'Track spending and keep supporting documents.': 'Suivez vos dépenses et conservez vos justificatifs.',
    'Manage properties, payments and rent receipts.': 'Gérez vos biens, les paiements et les quittances de loyer.',
    'Track employees, working time and remuneration.': 'Suivez vos employés, leur temps de travail et leur rémunération.',
    'Made for your everyday work.': 'Pour simplifier votre quotidien.', '⚙ Settings': '⚙ Paramètres', 'Settings': 'Paramètres',
    'Assistant': 'Assistant', 'Conversations': 'Conversations', '＋ New conversation': '＋ Nouvelle conversation',
    'Recent conversations': 'Conversations récentes', 'Your conversations will appear here.': 'Vos conversations apparaîtront ici.',
    'Load more': 'Afficher la suite', 'Your conversations, saved privately.': 'Vos conversations, enregistrées en privé.',
    'A little help for your everyday work.': 'Un coup de main au quotidien.',
    'Your personal and family assistant': 'Votre assistant personnel et familial',
    'Everyday organization for you and your household.': 'L’organisation du quotidien pour vous et votre foyer.',
    'What can I help you organize today?': 'Que souhaitez-vous organiser aujourd’hui ?',
    'Plan your day, organize family routines and work through everyday admin. Share what needs doing and I will help you prepare a practical plan.': 'Organisez votre journée, vos habitudes familiales et vos démarches du quotidien. Dites-moi ce qu’il faut faire et préparons un plan concret.',
    "Help me plan my family's week": 'Aide-moi à organiser la semaine en famille',
    'Make a checklist for household admin': 'Prépare une liste des démarches du foyer',
    'Help me plan meals and shopping': 'Aide-moi à prévoir les repas et les courses',
    'Tell me what needs organizing…': 'Que souhaitez-vous organiser…', 'Your message': 'Votre message',
    'Send ↑': 'Envoyer ↑', 'Use department resources': 'Utiliser les ressources de l’application',
    'A helpful starting point. Always review important information.': 'Une aide pour commencer. Vérifiez toujours les informations importantes.',
    'Changing these choices starts a new conversation.': 'Modifier ces choix démarre une nouvelle conversation.',
    'Loading your overview…': 'Chargement de votre tableau de bord…',
    'Updated just now · All accessible personal and shared spaces.': 'Mis à jour · Tous vos espaces personnels et partagés accessibles.',
    'Task completed.': 'Tâche terminée.', '✓ Done': '✓ Terminé', 'Overdue': 'En retard', 'Undated': 'Sans échéance',
    'Overdue · ': 'En retard · ', 'Due today · ': 'Pour aujourd’hui · ', 'Due · ': 'Échéance · ', 'No due date': 'Sans échéance',
    'Products to buy': 'Produits à acheter', 'Get started': 'Commencer',
    'No due or overdue tasks for this period.': 'Aucune tâche à échéance ou en retard pour cette période.',
    'Your overview could not be loaded.': 'Le tableau de bord n’a pas pu être chargé.',
    'Task could not be updated.': 'La tâche n’a pas pu être mise à jour.',
    'Your applications could not be loaded. Please reload the page.': 'Vos applications n’ont pas pu être chargées. Actualisez la page.',
    'Recorded spending · {month}': 'Dépenses enregistrées · {month}',
    'Active properties · {count} recorded payments without receipts': 'Biens actifs · {count} paiements enregistrés sans quittance',
    'Active employees · {hours}h {minutes} recorded in {month}': 'Employés actifs · {hours} h {minutes} enregistrées en {month}',
    '{count} to buy': '{count} à acheter', '{count} properties · {receipts} without receipt': '{count} biens · {receipts} sans quittance',
    '{count} employees': '{count} employés', '{period} · Includes overdue tasks.': '{period} · Inclut les tâches en retard.',
    'Without a due date · {count}': 'Sans échéance · {count}',
    'Showing up to {limit} due tasks and 3 undated tasks. {count} open tasks across the selected spaces.': 'Jusqu’à {limit} tâches à échéance et 3 sans échéance. {count} tâches ouvertes dans les espaces sélectionnés.',
    'Overview of recorded data · {month}': 'Données enregistrées · {month}'
  };
  function t(text, values = {}) {
    let result = language === 'fr' ? messages[text] ?? window.WorkFrenchMessages?.[text] ?? text : text;
    return result.replace(/\{(\w+)\}/g, (match, name) => values[name] ?? match);
  }
  function apply(root = document) {
    document.documentElement.lang = language;
    const marked = selector => [...(root.matches?.(selector) ? [root] : []), ...root.querySelectorAll(selector)];
    for (const node of marked('[data-i18n]')) { const translated=t(node.dataset.i18n); if(node.textContent!==translated)node.textContent=translated; }
    for (const node of marked('[data-i18n-placeholder]')) node.placeholder = t(node.dataset.i18nPlaceholder);
    for (const node of document.querySelectorAll('[data-language-select]')) node.value = language;
  }
  function label(node, text) {
    const catalogue={...window.WorkFrenchMessages,...messages};
    const source=Object.hasOwn(catalogue,text)?text:Object.keys(catalogue).find(key=>catalogue[key]===text);
    if(source){node.dataset.i18n=source;node.textContent=t(source);}
  }
  window.WorkLanguage = {t, label, get language() { return language; }, apply};
  function initialize() {
    apply();
    for (const select of document.querySelectorAll('[data-language-select]')) select.addEventListener('change', () => {
      if (!['en', 'fr'].includes(select.value)) return;
      language = select.value;
      try { localStorage.setItem(key, language); } catch {}
      apply();
      window.dispatchEvent(new Event('work-language-change'));
    });
  }
  initialize();
  // Applications insert authored panel templates after authentication. Only explicit
  // UI markers are translated; names, records, conversation text and inputs are untouched.
  new MutationObserver(changes => {
    for (const change of changes) for (const node of change.addedNodes) {
      if (node.nodeType === Node.ELEMENT_NODE) apply(node);
    }
  }).observe(document.body, {subtree:true, childList:true});
})();

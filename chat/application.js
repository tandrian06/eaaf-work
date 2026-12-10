const keyInput = document.querySelector("#application-key");
const model = document.querySelector("#model");
const form = document.querySelector("#composer");
const messageInput = document.querySelector("#message");
const transcript = document.querySelector("#messages");
const emptyState = document.querySelector("#empty-state");
const statusLine = document.querySelector("#status");
const errorLine = document.querySelector("#error");
const newChat = document.querySelector("#new-chat");
const send = document.querySelector("#send");
const useKnowledge = document.querySelector("#use-knowledge");
const retrieval = document.querySelector("#retrieval");
const retrievalControl = document.querySelector("#retrieval-control");
let semanticAvailable = false;
const spacePath = window.location.pathname;
let authMode = "key";
let csrfToken = "";
let userId = "";
let conversationId = null;
let conversationRevision = 0;
let retryTurn = null;
let historyCursor = null;
const conversationList = document.querySelector("#conversation-list");
const historyMore = document.querySelector("#history-more");
const authChannel = window.BroadcastChannel ? new BroadcastChannel("eaaf-work-auth") : null;
async function initializeControls() {
  try {
    const identityResponse = await fetch("/auth/me", { cache: "no-store" });
    if (identityResponse.status === 401) {
      window.location.assign(`/auth/login?return_to=${encodeURIComponent(spacePath)}`);
      return;
    }
    if (!identityResponse.ok) throw new Error("Sign-in state unavailable");
    const identity = await identityResponse.json();
    authMode = identity.mode;
    document.querySelector("#application-key-control").hidden = authMode !== "key";
    if (authMode === "oidc") {
      csrfToken = identity.csrf_token;
      userId = identity.user.id;
      keyInput.value = "";
      document.querySelector("#account-control").hidden = false;
      document.querySelector("#account-name").textContent = identity.user.display_name;
      document.querySelector("#access-note").dataset.i18n="Your conversations, saved privately."; document.querySelector("#access-note").textContent = window.WorkLanguage.t("Your conversations, saved privately.");
      document.querySelector("#saved-conversations").hidden = false;
      for (const link of document.querySelectorAll(".department-card")) {
        link.hidden = !identity.departments.includes(link.dataset.space);
      }
      for(const group of document.querySelectorAll('[data-app-group]')){const visible=[...group.querySelectorAll('.department-card')].some(link=>!link.hidden);group.hidden=!visible;document.querySelector('[data-group-label="'+group.dataset.appGroup+'"]').hidden=!visible;}
    }
    const response = await fetch(`${spacePath}/options`, { cache: "no-store" });
    if (!response.ok) throw new Error("Could not load models");
    const { models, knowledge, semantic } = await response.json();
    for (const { id, external } of models) {
      const label = id.includes('ergo') ? 'Amazon · Ergo' : id.includes('claude') ? 'Claude · Haiku' : id.includes('openai') ? 'OpenAI · Mini' : id.includes('mock') ? 'Demo assistant' : id;
      model.add(new Option(label, id));
    }
    if (!model.options.length) throw new Error("No models available");
    model.disabled = false;
    send.disabled = false;
    document.querySelector("#knowledge-control").hidden = !knowledge;
    semanticAvailable = semantic;
    retrievalControl.hidden = !semanticAvailable || !useKnowledge.checked;
    if (authMode === "oidc") {
      await refreshHistory();
      const selected = new URLSearchParams(window.location.search).get("conversation");
      if (selected) await openConversation(selected);
    }
  } catch {
    setError("Your application could not be loaded. Please reload the page.");
  }
}
initializeControls();
const slug = spacePath.split('/').at(-1);
const space = ({ general: 'global', employees: 'hr', rentals: 'it', groceries: 'marketing' })[slug] || slug;
document.documentElement.dataset.application = space;
const experiences = {
  global: { title: 'My assistant', label: 'Your personal and family assistant', description: 'Everyday organization for you and your household.', heading: 'What can I help you organize today?', symbol: '✦', prompts: ["Help me plan my family's week", 'Make a checklist for household admin', 'Help me plan meals and shopping'] },
  hr: { label: 'Your employee support', title: 'My Employees', description: 'Your people, working time and monthly follow-up.', heading: 'How can I help with your team?', symbol: 'H', prompts: ['Help me prepare an employee record', 'What should I record for attendance?', 'Help me organize attendance for a nanny'] },
  it: { label: 'Your rental support', title: 'My Rentals', description: 'A helping hand with your rental questions.', heading: 'How can I help with your rentals?', symbol: 'R', prompts: ['Help me prepare a rent payment summary', 'What information should I gather for a rent receipt?', 'Help me organize my tenant information'] },
  marketing: { label: 'Your household shopping support', title: 'My Groceries', description: 'Make everyday shopping a little easier.', heading: 'What do you need for your household?', symbol: 'G', prompts: ['Help me create a shopping list', 'Organize my groceries by category', 'Help me plan a grocery budget'] },
};
const experience = experiences[space];
document.querySelector('#page-title').textContent = experience.title;
document.querySelector('#app-description').textContent = experience.description;
document.querySelector('#welcome-title').textContent = experience.heading;
document.querySelector('#welcome-label').textContent = experience.label;
document.querySelector('#message').placeholder=space==='global'?'Tell me what needs organizing…':'Ask a question…';
document.querySelector('#welcome-symbol').textContent = experience.symbol;
document.querySelector('#welcome-description').textContent = space === 'hr'
  ? 'Use Employees to save details and rates, and Monthly summary to record working time and allowances. Conversations do not read or edit those records.'
  : space === 'it' ? 'Explore rental questions here. Use Rentals & receipts to save your properties and download monthly receipts after confirming payment.'
  : space === 'marketing' ? 'Use Shopping list to save products and mark them bought. Conversations do not read or change the list. Live prices are not connected.'
  : 'Plan your day, organize family routines and work through everyday admin. Share what needs doing and I will help you prepare a practical plan.';
document.title = `${experience.title} · EAAF Everyday`;
for (const link of document.querySelectorAll('.department-card')) {
  if (link.dataset.space === space && new URL(link.href).pathname === spacePath) link.setAttribute('aria-current', 'page');
}
function localizeExperience() {
  const t=window.WorkLanguage.t;
  for(const [id,text] of [['#page-title',experience.title],['#app-description',experience.description],['#welcome-title',experience.heading],['#welcome-label',experience.label]]) {
    const node=document.querySelector(id);node.dataset.i18n=text;node.textContent=t(text);
  }
  document.querySelector('#suggestions').replaceChildren();
  for (const prompt of experience.prompts) {
    const button=document.createElement('button');button.type='button';button.textContent=t(prompt);
    button.addEventListener('click',()=>{if(!pending){messageInput.value=t(prompt);messageInput.focus();}});
    document.querySelector('#suggestions').append(button);
  }
  // User messages and an unsent draft are deliberately kept verbatim.
  const description=document.querySelector('#welcome-description');
  if(!description.dataset.original)description.dataset.original=description.textContent;
  description.dataset.i18n=description.dataset.original;
  description.textContent=t(description.dataset.original);
  messageInput.placeholder=t(space==='global'?'Tell me what needs organizing…':'Ask a question…');
}
localizeExperience();
window.addEventListener('work-language-change',localizeExperience);
window.addEventListener("pagehide", () => {
  activeRequest?.abort();
  keyInput.value = "";
  syncKey();
  clearConversation();
  conversationList.replaceChildren();
});
window.addEventListener("pageshow", (event) => { if (event.persisted) window.location.reload(); });

let history = [];
let conversationKey = "";
let pending = false;
let activeRequest = null;

authChannel?.addEventListener("message", (event) => {
  if (event.data === "signed-out") {
    activeRequest?.abort();
    clearConversation();
    window.location.assign("/auth/signed-out");
  }
});
document.querySelector("#sign-out").addEventListener("click", async () => {
  activeRequest?.abort();
  const response = await fetch("/auth/logout", { method: "POST", headers: { "X-CSRF-Token": csrfToken } });
  if (!response.ok) { window.location.assign("/auth/signed-out"); return; }
  const result = await response.json();
  clearConversation();
  authChannel?.postMessage("signed-out");
  window.location.assign(result.logout_url);
});
document.addEventListener("visibilitychange", async () => {
  if (authMode !== "oidc" || document.visibilityState !== "visible") return;
  try {
    const response = await fetch("/auth/me", { cache: "no-store" });
    const current = response.ok ? await response.json() : null;
    if (!current || current.user.id !== userId || current.csrf_token !== csrfToken) {
      activeRequest?.abort();
      clearConversation();
      window.location.reload();
    }
  } catch { /* The next request will report a connection failure. */ }
});

function setError(message = "") {
  errorLine.hidden = !message;
  errorLine.textContent = message;
}

function clearConversation() {
  history = [];
  transcript.replaceChildren();
  emptyState.hidden = false;
  statusLine.textContent = "";
  setError();
}

function selectConversation(identifier) {
  conversationId = identifier;
  const url = new URL(window.location.href);
  if (identifier) url.searchParams.set("conversation", identifier);
  else url.searchParams.delete("conversation");
  window.history.replaceState(null, "", url);
  for (const button of conversationList.querySelectorAll("button")) {
    button.setAttribute("aria-current", String(button.dataset.conversation === identifier));
  }
}

function startNewConversation() {
  clearConversation();
  selectConversation(null);
  conversationRevision = 0;
  retryTurn = null;
}

async function historyFetch(path, options = {}) {
  const response = await fetch(path, { cache: "no-store", redirect: "error", ...options });
  if (response.status === 401) {
    clearConversation();
    conversationList.replaceChildren();
    window.location.assign(`/auth/login?return_to=${encodeURIComponent(spacePath)}`);
    throw new Error("Sign in again to continue.");
  }
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(result?.detail || "Could not access saved conversations.");
  return result;
}

async function refreshHistory(more = false) {
  const suffix = more && historyCursor ? `?cursor=${encodeURIComponent(historyCursor)}` : "";
  const result = await historyFetch(`${spacePath}/conversations${suffix}`);
  if (!more) conversationList.replaceChildren();
  for (const conversation of result.conversations) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.conversation = conversation.id;
    button.setAttribute("aria-current", String(conversation.id === conversationId));
    button.textContent = conversation.title;
    const date = document.createElement("small");
    date.textContent = new Date(conversation.updated_at).toLocaleString();
    button.append(date);
    button.addEventListener("click", () => {
      if (pending) return;
      openConversation(conversation.id).catch((error) => setError(error.message));
    });
    item.append(button);
    conversationList.append(item);
  }
  historyCursor = result.next_cursor;
  historyMore.hidden = !historyCursor;
  document.querySelector("#history-empty").hidden = conversationList.childElementCount > 0;
}

async function openConversation(identifier) {
  setPending(true);
  try {
    const saved = await historyFetch(`${spacePath}/conversations/${encodeURIComponent(identifier)}`);
    clearConversation();
    selectConversation(saved.id);
    conversationRevision = saved.revision;
    retryTurn = null;
    history = saved.messages.map(({ role, content }) => ({ role, content }));
    emptyState.hidden = history.length > 0;
    for (const message of saved.messages) appendMessage(message, message.sources || []);
    if (![...model.options].some((option) => option.value === saved.model)) {
      model.add(new Option(`${saved.model} (unavailable)`, saved.model));
    }
    model.value = saved.model;
    useKnowledge.checked = saved.use_knowledge;
    retrieval.value = saved.retrieval;
    retrievalControl.hidden = !semanticAvailable || !useKnowledge.checked;
    messageInput.value = "";
    statusLine.textContent = saved.generating ? "A reply is still being generated. Reopen this conversation shortly." : "Saved conversation loaded.";
  } finally { setPending(false); }
}

historyMore.addEventListener("click", () => {
  if (!pending) refreshHistory(true).catch((error) => setError(error.message));
});

async function sendSavedMessage(content) {
  if (!conversationId) {
    const created = await historyFetch(`${spacePath}/conversations`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({ model: model.value, use_knowledge: useKnowledge.checked, retrieval: retrieval.value }),
    });
    selectConversation(created.id);
    conversationRevision = created.revision;
  }
  if (!retryTurn || retryTurn.content !== content) {
    retryTurn = { request_id: crypto.randomUUID(), revision: conversationRevision, content };
  }
  const result = await historyFetch(`${spacePath}/conversations/${conversationId}/turns`, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
    body: JSON.stringify(retryTurn),
  });
  conversationRevision = result.revision;
  retryTurn = null;
  const userMessage = { role: "user", content };
  history.push(userMessage, result.message);
  emptyState.hidden = true;
  appendMessage(userMessage);
  appendMessage(result.message, result.sources);
  messageInput.value = "";
  statusLine.textContent = 'Conversation saved';
  try { await refreshHistory(); } catch { setError("Reply saved. Reload the page to refresh the conversation list."); }
}

function syncKey() {
  const key = keyInput.value.trim();
  if (key !== conversationKey) {
    conversationKey = key;
    clearConversation();
    messageInput.value = "";
  }
}

function setPending(value) {
  pending = value;
  for (const control of [keyInput, model, messageInput, newChat, send, useKnowledge, retrieval]) {
    control.disabled = value;
  }
}

function appendMessage({ role, content }, sources = []) {
  const item = document.createElement("li");
  item.className = `message ${role}`;
  const heading = document.createElement("strong");
  heading.textContent = role === "user" ? "You" : "Assistant";
  const body = document.createElement("p");
  body.textContent = content;
  item.append(heading, body);
  if (sources.length) {
    const details = document.createElement("details");
    details.className = "sources";
    const summary = document.createElement("summary");
    summary.textContent = `Sources · ${sources.length}`;
    const list = document.createElement("ol");
    for (const source of sources) {
      const entry = document.createElement("li");
      const title = document.createElement("strong");
      title.textContent = source.title;
      const excerpt = document.createElement("p");
      excerpt.textContent = source.excerpt;
      entry.append(title, excerpt);
      list.append(entry);
    }
    details.append(summary, list);
    item.append(details);
  }
  transcript.append(item);
}

keyInput.addEventListener("input", syncKey);
useKnowledge.addEventListener("change", () => {
  retrievalControl.hidden = !semanticAvailable || !useKnowledge.checked;
  startNewConversation();
});
retrieval.addEventListener("change", startNewConversation);
model.addEventListener("change", startNewConversation);
newChat.addEventListener("click", () => {
  startNewConversation();
  messageInput.value = "";
  messageInput.focus();
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pending || !model.value) return;

  const key = keyInput.value.trim();
  const content = messageInput.value.trim();
  if (key !== conversationKey) {
    conversationKey = key;
    clearConversation();
  } else {
    setError();
    statusLine.textContent = "";
  }
  if (authMode === "key" && !key) {
    setError("Enter an application key.");
    keyInput.focus();
    return;
  }
  if (!content) {
    setError("Enter a message to send.");
    messageInput.focus();
    return;
  }

  if (authMode === "oidc") {
    setPending(true);
    statusLine.textContent = "Preparing your answer…";
    try { await sendSavedMessage(content); }
    catch (error) { setError(error.message || "Could not save this reply. Reopen the conversation to check its status."); }
    finally { setPending(false); messageInput.focus(); }
    return;
  }

  const userMessage = { role: "user", content };
  const requestedModel = model.value;
  const request = new AbortController();
  activeRequest = request;
  setPending(true);
  statusLine.textContent = "Preparing your answer…";

  try {
    const response = await fetch(`${spacePath}/completions`, {
      method: "POST",
      headers: authMode === "oidc"
        ? { "Content-Type": "application/json", "X-CSRF-Token": csrfToken }
        : { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
      body: JSON.stringify({
        model: requestedModel,
        messages: [...history, userMessage],
        use_knowledge: useKnowledge.checked,
        retrieval: useKnowledge.checked ? retrieval.value : "keyword",
      }),
      cache: "no-store",
      redirect: "error",
      signal: request.signal,
    });
    const result = await response.json().catch(() => null);
    if (request.signal.aborted) return;
    if (!response.ok) {
      if (authMode === "oidc" && response.status === 401) {
        clearConversation();
        window.location.assign(`/auth/login?return_to=${encodeURIComponent(spacePath)}`);
        return;
      }
      const detail = typeof result?.detail === "string" ? result.detail : "Gateway request failed";
      setError(detail);
      return;
    }
    const reply = result?.choices?.[0]?.message?.content;
    if (typeof reply !== "string") {
      setError("The answer could not be displayed. Please try again.");
      return;
    }
    const assistantMessage = { role: "assistant", content: reply };
    history.push(userMessage, assistantMessage);
    emptyState.hidden = true;
    appendMessage(userMessage);
    appendMessage(assistantMessage, Array.isArray(result.sources) ? result.sources : []);
    messageInput.value = "";
    statusLine.textContent = 'Answer ready';
  } catch {
    if (!request.signal.aborted) {
      setError("Your application is temporarily unavailable. Please try again.");
    }
  } finally {
    activeRequest = null;
    if (errorLine.textContent) statusLine.textContent = "";
    setPending(false);
    messageInput.focus();
  }
});

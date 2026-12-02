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
      document.querySelector("#access-title").textContent = "Your workspace";
      document.querySelector("#access-note").textContent = "Department access is managed through your account. This conversation stays in this tab.";
      for (const link of document.querySelectorAll(".department-card")) {
        link.hidden = !identity.departments.includes(link.dataset.space);
      }
    }
    const response = await fetch(`${spacePath}/options`, { cache: "no-store" });
    if (!response.ok) throw new Error("Could not load models");
    const { models, knowledge, semantic } = await response.json();
    for (const { id, external } of models) {
      model.add(new Option(external ? `${id} (external, billed)` : id, id));
    }
    if (!model.options.length) throw new Error("No models available");
    model.disabled = false;
    send.disabled = false;
    document.querySelector("#knowledge-control").hidden = !knowledge;
    semanticAvailable = semantic;
    retrievalControl.hidden = !semanticAvailable || !useKnowledge.checked;
  } catch {
    setError("Could not load models for this space. Reload the page to try again.");
  }
}
initializeControls();
const space = spacePath.split("/").at(-1);
document.documentElement.dataset.chatSpace = space;
if (space === "global") {
  document.querySelector("#portal-intro").hidden = false;
  document.querySelector("#departments").hidden = false;
} else {
  const department = [...document.querySelectorAll(".department-card")]
    .find((link) => link.dataset.space === space);
  const title = `${department?.dataset.label ?? space} App`;
  document.querySelector("#page-title").textContent = title;
  document.querySelector("#chat-title").textContent = "Chat";
  document.querySelector("#back-to-portal").hidden = false;
  document.title = `${title} · EAAF`;
}
window.addEventListener("pagehide", () => {
  activeRequest?.abort();
  keyInput.value = "";
  syncKey();
  clearConversation();
});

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
  clearConversation();
});
retrieval.addEventListener("change", clearConversation);
newChat.addEventListener("click", () => {
  clearConversation();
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

  const userMessage = { role: "user", content };
  const requestedModel = model.value;
  const request = new AbortController();
  activeRequest = request;
  setPending(true);
  statusLine.textContent = "Waiting for the gateway…";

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
      setError(`HTTP ${response.status} · ${detail}`);
      return;
    }
    const reply = result?.choices?.[0]?.message?.content;
    if (typeof reply !== "string") {
      setError("The gateway returned an unexpected response.");
      return;
    }
    const assistantMessage = { role: "assistant", content: reply };
    history.push(userMessage, assistantMessage);
    emptyState.hidden = true;
    appendMessage(userMessage);
    appendMessage(assistantMessage, Array.isArray(result.sources) ? result.sources : []);
    messageInput.value = "";
    statusLine.textContent = `HTTP ${response.status} · ${requestedModel}`;
  } catch {
    if (!request.signal.aborted) {
      setError("Could not reach the gateway. Check that the local stack is running.");
    }
  } finally {
    activeRequest = null;
    if (errorLine.textContent) statusLine.textContent = "";
    setPending(false);
    messageInput.focus();
  }
});

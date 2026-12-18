const settingsPanel = document.querySelector("#settings-panel");
const settingsToggle = document.querySelector("#settings-toggle");
const settingsForm = document.querySelector("#settings-form");
const settingsError = document.querySelector("#settings-error");
const chatForm = document.querySelector("#chat-form");
const promptInput = document.querySelector("#prompt");
const messagesElement = document.querySelector("#messages");
const welcomeElement = document.querySelector("#welcome");
const sendButton = document.querySelector("#send-button");
const connectionLabel = document.querySelector("#connection-label");
const connectionDot = document.querySelector("#connection-dot");

let conversation = [];
let busy = false;

function showSettings(show) {
  settingsPanel.hidden = !show;
  settingsToggle.setAttribute("aria-expanded", String(show));
  if (show) document.querySelector("#base-url").focus();
}

function setConnection(message, state) {
  connectionLabel.textContent = message;
  connectionDot.className = "connection-dot" + (state ? " " + state : "");
}

async function requestJson(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

function updateSettingsForm(config) {
  document.querySelector("#base-url").value = config.base_url;
  document.querySelector("#model").value = config.model;
  document.querySelector("#temperature").value = config.temperature;
  document.querySelector("#max-tokens").value = config.max_tokens;
  document.querySelector("#system-prompt").value = config.system_prompt;
  document.querySelector("#key-status").textContent = config.has_api_key
    ? "An API key is available. Enter a new key to save it locally."
    : "API key is not hardcoded. Save one locally or set GAIA_API_KEY.";
  document.querySelector("#clear-api-key").checked = false;
  if (config.model) setConnection(config.model, "ready");
}

function addMessage(role, content, isError = false) {
  welcomeElement.hidden = true;
  const message = document.createElement("article");
  message.className = `message ${role}${isError ? " error" : ""}`;
  const label = document.createElement("span");
  label.className = "message-label";
  label.textContent = isError ? "Error" : role === "user" ? "You" : "Gaia";
  const text = document.createElement("div");
  text.textContent = content;
  message.append(label, text);
  messagesElement.append(message);
  messagesElement.scrollTop = messagesElement.scrollHeight;
  return message;
}

function setBusy(value) {
  busy = value;
  sendButton.disabled = value;
  promptInput.disabled = value;
  sendButton.querySelector("span:first-child").textContent = value ? "Thinking" : "Send";
}

settingsToggle.addEventListener("click", () => showSettings(settingsPanel.hidden));
document.querySelector("#close-settings").addEventListener("click", () => showSettings(false));
document.querySelector("#clear-chat").addEventListener("click", () => {
  conversation = [];
  messagesElement.replaceChildren(welcomeElement);
  welcomeElement.hidden = false;
});

document.querySelector("#clear-api-key").addEventListener("change", (event) => {
  if (event.currentTarget.checked) document.querySelector("#api-key").value = "";
});

settingsForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  settingsError.textContent = "";
  const submitButton = document.querySelector("#save-settings");
  submitButton.disabled = true;
  try {
    const config = await requestJson("/api/config", {
      method: "POST",
      body: JSON.stringify({
        base_url: document.querySelector("#base-url").value,
        model: document.querySelector("#model").value,
        api_key: document.querySelector("#api-key").value,
        clear_api_key: document.querySelector("#clear-api-key").checked,
        temperature: Number(document.querySelector("#temperature").value),
        max_tokens: Number(document.querySelector("#max-tokens").value),
        system_prompt: document.querySelector("#system-prompt").value,
      }),
    });
    document.querySelector("#api-key").value = "";
    updateSettingsForm(config);
    setConnection(config.model, "ready");
    showSettings(false);
  } catch (error) {
    settingsError.textContent = error.message;
  } finally {
    submitButton.disabled = false;
  }
});

chatForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const content = promptInput.value.trim();
  if (!content || busy) return;

  conversation.push({ role: "user", content });
  addMessage("user", content);
  promptInput.value = "";
  promptInput.style.height = "auto";
  setBusy(true);
  setConnection("Generating response", "");
  const thinkingMessage = addMessage("assistant", "Thinking…");

  try {
    const result = await requestJson("/api/chat", {
      method: "POST",
      body: JSON.stringify({ messages: conversation }),
    });
    conversation.push({ role: "assistant", content: result.content });
    thinkingMessage.querySelector("div").textContent = result.content;
    setConnection(document.querySelector("#model").value || "Ready", "ready");
  } catch (error) {
    thinkingMessage.remove();
    conversation.pop();
    addMessage("assistant", error.message, true);
    setConnection("Connection error", "error");
  } finally {
    setBusy(false);
    promptInput.focus();
  }
});

promptInput.addEventListener("input", () => {
  promptInput.style.height = "auto";
  promptInput.style.height = `${Math.min(promptInput.scrollHeight, 160)}px`;
});

promptInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});

async function initialize() {
  try {
    updateSettingsForm(await requestJson("/api/config"));
  } catch (error) {
    setConnection("Settings unavailable", "error");
    addMessage("assistant", error.message, true);
  }
}

initialize();

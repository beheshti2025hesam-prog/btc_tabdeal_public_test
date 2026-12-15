const form = document.querySelector("#connect-form");
const input = document.querySelector("#server-url");
const status = document.querySelector("#status");
const button = document.querySelector("#connect-button");
const STORAGE_KEY = "hes.client.server-origin";

try {
  const saved = window.localStorage.getItem(STORAGE_KEY);
  if (saved) {
    input.value = saved;
    status.textContent = "A server address is saved on this device. Connect when ready.";
  }
} catch {
  status.textContent = "Local settings are unavailable. Enter the server address to continue.";
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  status.textContent = "";
  button.disabled = true;

  try {
    const parsed = new URL(input.value.trim());
    if (parsed.protocol !== "https:" || parsed.username || parsed.password ||
        parsed.search || parsed.hash || (parsed.pathname !== "/" && parsed.pathname !== "") ||
        (parsed.port && parsed.port !== "443")) {
      throw new Error("Use an HTTPS origin only, without credentials, path, query or a custom port.");
    }

    const serverUrl = parsed.origin;
    const invoke = window.__TAURI__?.core?.invoke;
    if (typeof invoke !== "function") {
      throw new Error("Native app bridge is unavailable. Open the installed HES application.");
    }

    await invoke("connect_to_server", { serverUrl });
    try {
      window.localStorage.setItem(STORAGE_KEY, serverUrl);
    } catch {
      // The address is non-secret; failure to persist must not block this connection.
    }
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : "Connection could not be started.";
    button.disabled = false;
  }
});

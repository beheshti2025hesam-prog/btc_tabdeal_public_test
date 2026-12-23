import { normalizeApprovedServerOrigin } from "./url-policy.mjs";

const form = document.querySelector("#connect-form");
const input = document.querySelector("#server-url");
const status = document.querySelector("#status");
const button = document.querySelector("#connect-button");
const languagePicker = document.querySelector("#language");
const STORAGE_KEY = "hes.client.server-origin";
const LANGUAGE_KEY = "hes.client.language";
const updatePanel = document.querySelector("#update-panel");
const updateStatus = document.querySelector("#update-status");
const updateCheckButton = document.querySelector("#update-check-button");
const updateInstallButton = document.querySelector("#update-install-button");
const biometricLockPanel = document.querySelector("#biometric-lock");
const biometricLockStatus = document.querySelector("#biometric-lock-status");
const biometricUnlockButton = document.querySelector("#biometric-unlock-button");
const biometricSettingsPanel = document.querySelector("#biometric-settings");
const biometricSettingsStatus = document.querySelector("#biometric-settings-status");
const biometricEnableButton = document.querySelector("#biometric-enable-button");
const biometricDisableButton = document.querySelector("#biometric-disable-button");
const connectCard = document.querySelector(".connect-card");
const isAndroidApp = /Android/i.test(navigator.userAgent);
let updatePollTimer = null;

const messages = {
  fa: {
    pageTitle: "عنوان برنامه HES Trade Agent", urlPlaceholder: "https://hes-app.tail27d155.ts.net:8443",
    subtitle: "مادر ایجنت · اتصال امن", languageLabel: "زبان",
    eyebrow: "مرکز فرماندهی خصوصی معاملات", title: "اتصال به HES",
    intro: "آدرس رسمی HTTPS سرویس HES را وارد کنید. این برنامه به همان Mother Agent فعلی متصل می‌شود و موتور معاملاتی جداگانه‌ای اجرا نمی‌کند.",
    addressLabel: "آدرس امن HES", connect: "اتصال امن",
    initialStatus: "هنوز آدرسی ذخیره نشده است.",
    savedStatus: "آدرس سرویس روی این دستگاه ذخیره شده است. هر زمان آماده بودید متصل شوید.",
    security: "فقط آدرس را وارد کنید. رمز عبور، توکن، کلید Tailscale، کلید SSH یا کلید صرافی را اینجا وارد نکنید.",
    boundary: "آدرس باید میزبان رسمی HES و HTTPS روی پورت ۴۴۳ یا ۸۴۴۳ باشد. آدرس‌های دیگر پذیرفته نمی‌شوند.",
    footer1: "یک هسته HES · ویندوز · مک · اندروید",
    footer2: "اجرای معامله همچنان تحت کنترل Risk Gate سمت سرور است.",
    bridgeError: "پل ارتباطی برنامه در دسترس نیست. نسخه نصب‌شده HES را اجرا کنید.",
    urlError: "فقط میزبان رسمی HES روی HTTPS با پورت ۴۴۳ یا ۸۴۴۳ مجاز است؛ بدون مسیر، پارامتر یا اطلاعات ورود.",
    connectionError: "شروع اتصال ممکن نشد.",
    connecting: "در حال بررسی آدرس امن و اتصال به HES…",
    navigationPending: "درخواست اتصال پذیرفته شد؛ در انتظار باز شدن صفحه HES…",
    navigationTimeout: "فرمان اتصال اجرا شد، اما صفحه HES باز نشد. اتصال شبکه یا گزارش خطای برنامه را بررسی می‌کنیم.",
    updateTitle: "به‌روزرسانی HES", updateIntro: "بررسی نسخه رسمی و نصب امن", updateCheck: "بررسی به‌روزرسانی", updateInstall: "نصب نسخه آماده", updateChecking: "در حال بررسی نسخه جدید…", updateDownloading: "نسخه جدید در پس‌زمینه در حال دانلود است.", updateReady: "فایل بررسی شد؛ برای نصب تأیید کنید.", updateInstalled: "نسخه جدید نصب شده است.", updateUpToDate: "برنامه به‌روز است.", updateDisabled: "کانال رسمی انتشار هنوز پیکربندی نشده است.", updatePermission: "اجازه نصب از این برنامه را فعال کنید و دوباره نصب را بزنید.", updateInstaller: "صفحه نصب اندروید باز شد؛ نصب را آنجا تأیید کنید.", updateError: "بررسی به‌روزرسانی ناموفق بود.", biometricLockTitle: "قفل امن HES", biometricLockPrompt: "برای ادامه، هویت خود را تأیید کنید.", biometricUnlock: "ورود با اثرانگشت", biometricSettingsTitle: "ورود امن", biometricSettingsIntro: "قفل برنامه با اثرانگشت یا قفل صفحه گوشی", biometricEnable: "فعال‌سازی ورود با اثرانگشت", biometricDisable: "غیرفعال‌سازی قفل", biometricEnabled: "قفل بیومتریک فعال است؛ در اجرای بعدی تأیید هویت لازم است.", biometricDisabled: "قفل بیومتریک غیرفعال است.", biometricUnavailable: "اثر انگشت یا قفل امن صفحه روی این گوشی آماده نیست.", biometricAuthFailed: "تأیید هویت انجام نشد. دوباره تلاش کنید.", biometricBridgeError: "قابلیت احراز هویت امن در دسترس نیست."
  },
  en: {
    pageTitle: "HES Trade Agent", urlPlaceholder: "https://hes-app.tail27d155.ts.net:8443",
    subtitle: "Mother Agent · Secure connection", languageLabel: "Language",
    eyebrow: "PRIVATE TRADING COMMAND CENTER", title: "Connect to HES",
    intro: "Enter the official HTTPS address for HES. This app connects to your existing Mother Agent; it does not run a separate trading engine.",
    addressLabel: "Secure HES address", connect: "Connect securely",
    initialStatus: "No server address configured.",
    savedStatus: "A server address is saved on this device. Connect when ready.",
    security: "Enter an address only. Never enter a password, access token, Tailscale key, SSH key or exchange key here.",
    boundary: "Use only the approved HES hostname over HTTPS on port 443 or 8443. Other hosts and ports are rejected.",
    footer1: "One HES core · Windows · macOS · Android",
    footer2: "Trading execution remains governed by the server-side Risk Gate.",
    bridgeError: "Native app bridge is unavailable. Open the installed HES application.",
    urlError: "Use only the approved HES HTTPS origin on port 443 or 8443, without credentials, path or query.",
    connectionError: "Connection could not be started.",
    connecting: "Validating the secure address and connecting to HES…",
    navigationPending: "Connection request accepted; waiting for the HES page…",
    navigationTimeout: "The connection command ran, but the HES page did not open. Check network access or app diagnostics.",
    updateTitle: "HES update", updateIntro: "Check the official release and install safely", updateCheck: "Check for updates", updateInstall: "Install verified update", updateChecking: "Checking for a new version…", updateDownloading: "The update is downloading in the background.", updateReady: "The APK passed verification. Confirm to install.", updateInstalled: "The latest version is installed.", updateUpToDate: "The app is up to date.", updateDisabled: "The official release channel is not configured yet.", updatePermission: "Allow HES to install apps in Android settings, then tap Install again.", updateInstaller: "Android installer opened. Confirm the installation there.", updateError: "Update check failed.", biometricLockTitle: "HES app lock", biometricLockPrompt: "Verify your identity to continue.", biometricUnlock: "Unlock with fingerprint", biometricSettingsTitle: "Secure sign-in", biometricSettingsIntro: "Protect HES with biometrics or your phone screen lock", biometricEnable: "Enable biometric sign-in", biometricDisable: "Disable app lock", biometricEnabled: "Biometric lock is enabled. Verification is required next time you open HES.", biometricDisabled: "Biometric lock is disabled.", biometricUnavailable: "A supported fingerprint or secure screen lock is not available.", biometricAuthFailed: "Authentication failed. Please try again.", biometricBridgeError: "Secure authentication is unavailable."
  },
  de: {
    pageTitle: "HES Trade Agent", urlPlaceholder: "https://hes-app.tail27d155.ts.net:8443",
    subtitle: "Mother Agent · Sichere Verbindung", languageLabel: "Sprache",
    eyebrow: "PRIVATES TRADING-COMMAND-CENTER", title: "Mit HES verbinden",
    intro: "Geben Sie die offizielle HTTPS-Adresse von HES ein. Diese App verbindet sich mit Ihrem bestehenden Mother Agent und betreibt keine separate Trading-Engine.",
    addressLabel: "Sichere HES-Adresse", connect: "Sicher verbinden",
    initialStatus: "Keine Serveradresse gespeichert.",
    savedStatus: "Eine Serveradresse ist auf diesem Gerät gespeichert. Sie können sich jederzeit verbinden.",
    security: "Geben Sie nur eine Adresse ein. Niemals Passwort, Zugriffstoken, Tailscale-, SSH- oder Börsenschlüssel eingeben.",
    boundary: "Verwenden Sie nur den freigegebenen HES-Host über HTTPS auf Port 443 oder 8443. Andere Hosts und Ports werden abgelehnt.",
    footer1: "Ein HES-Kern · Windows · macOS · Android",
    footer2: "Die Handelsausführung bleibt durch das serverseitige Risk Gate geschützt.",
    bridgeError: "Die native App-Schnittstelle ist nicht verfügbar. Öffnen Sie die installierte HES-App.",
    urlError: "Nur der freigegebene HES-HTTPS-Ursprung auf Port 443 oder 8443 ohne Zugangsdaten, Pfad oder Abfrage ist zulässig.",
    connectionError: "Die Verbindung konnte nicht gestartet werden.",
    connecting: "Sichere Adresse wird geprüft und Verbindung zu HES wird hergestellt…",
    navigationPending: "Verbindungsanfrage angenommen; HES-Seite wird geöffnet…",
    navigationTimeout: "Der Verbindungsbefehl wurde ausgeführt, aber die HES-Seite wurde nicht geöffnet. Netzwerk oder App-Diagnose prüfen.",
    updateTitle: "HES-Aktualisierung", updateIntro: "Offizielle Version prüfen und sicher installieren", updateCheck: "Nach Updates suchen", updateInstall: "Geprüftes Update installieren", updateChecking: "Suche nach einer neuen Version…", updateDownloading: "Das Update wird im Hintergrund heruntergeladen.", updateReady: "Die APK wurde geprüft. Bestätigen Sie die Installation.", updateInstalled: "Die aktuelle Version ist installiert.", updateUpToDate: "Die App ist aktuell.", updateDisabled: "Der offizielle Release-Kanal ist noch nicht konfiguriert.", updatePermission: "Erlauben Sie HES die App-Installation in Android und tippen Sie erneut auf Installieren.", updateInstaller: "Der Android-Installer ist geöffnet. Bestätigen Sie dort die Installation.", updateError: "Update-Prüfung fehlgeschlagen.", biometricLockTitle: "HES-App-Sperre", biometricLockPrompt: "Bestätigen Sie Ihre Identität, um fortzufahren.", biometricUnlock: "Mit Fingerabdruck entsperren", biometricSettingsTitle: "Sichere Anmeldung", biometricSettingsIntro: "HES mit Biometrie oder Displaysperre schützen", biometricEnable: "Biometrische Anmeldung aktivieren", biometricDisable: "App-Sperre deaktivieren", biometricEnabled: "Biometrische Sperre aktiv. Beim nächsten Start ist eine Bestätigung erforderlich.", biometricDisabled: "Biometrische Sperre ist deaktiviert.", biometricUnavailable: "Kein unterstützter Fingerabdruck oder sichere Displaysperre verfügbar.", biometricAuthFailed: "Authentifizierung fehlgeschlagen. Bitte erneut versuchen.", biometricBridgeError: "Sichere Authentifizierung ist nicht verfügbar."
  },
  fr: {
    pageTitle: "HES Trade Agent", urlPlaceholder: "https://hes-app.tail27d155.ts.net:8443",
    subtitle: "Mother Agent · Connexion sécurisée", languageLabel: "Langue",
    eyebrow: "CENTRE DE COMMANDE DE TRADING PRIVÉ", title: "Se connecter à HES",
    intro: "Saisissez l’adresse HTTPS officielle de HES. Cette application se connecte à votre Mother Agent existant et n’exécute pas de moteur de trading séparé.",
    addressLabel: "Adresse HES sécurisée", connect: "Connexion sécurisée",
    initialStatus: "Aucune adresse serveur configurée.",
    savedStatus: "Une adresse serveur est enregistrée sur cet appareil. Connectez-vous lorsque vous êtes prêt.",
    security: "Saisissez uniquement une adresse. Ne saisissez jamais de mot de passe, jeton, clé Tailscale, SSH ou de plateforme d’échange ici.",
    boundary: "Utilisez uniquement l’hôte HES approuvé en HTTPS sur le port 443 ou 8443. Les autres hôtes et ports sont refusés.",
    footer1: "Un cœur HES · Windows · macOS · Android",
    footer2: "L’exécution des transactions reste contrôlée par le Risk Gate côté serveur.",
    bridgeError: "Le pont natif de l’application est indisponible. Ouvrez l’application HES installée.",
    urlError: "Utilisez uniquement l’origine HTTPS HES approuvée sur le port 443 ou 8443, sans identifiants, chemin ni requête.",
    connectionError: "La connexion n’a pas pu démarrer.",
    connecting: "Validation de l’adresse sécurisée et connexion à HES…",
    navigationPending: "Demande acceptée ; ouverture de la page HES…",
    navigationTimeout: "La commande a été exécutée, mais la page HES ne s’est pas ouverte. Vérifiez le réseau ou le diagnostic de l’application.",
    updateTitle: "Mise à jour HES", updateIntro: "Vérifier la version officielle et installer en sécurité", updateCheck: "Vérifier les mises à jour", updateInstall: "Installer la mise à jour vérifiée", updateChecking: "Recherche d’une nouvelle version…", updateDownloading: "La mise à jour se télécharge en arrière-plan.", updateReady: "L’APK est vérifié. Confirmez pour installer.", updateInstalled: "La dernière version est installée.", updateUpToDate: "L’application est à jour.", updateDisabled: "Le canal officiel de publication n’est pas encore configuré.", updatePermission: "Autorisez HES à installer des applications dans Android, puis appuyez à nouveau sur Installer.", updateInstaller: "L’installateur Android est ouvert. Confirmez l’installation ici.", updateError: "Échec de la vérification des mises à jour.", biometricLockTitle: "Verrouillage HES", biometricLockPrompt: "Confirmez votre identité pour continuer.", biometricUnlock: "Déverrouiller par empreinte", biometricSettingsTitle: "Connexion sécurisée", biometricSettingsIntro: "Protégez HES par biométrie ou verrouillage du téléphone", biometricEnable: "Activer la connexion biométrique", biometricDisable: "Désactiver le verrouillage", biometricEnabled: "Verrouillage biométrique activé. Une vérification sera requise au prochain lancement.", biometricDisabled: "Verrouillage biométrique désactivé.", biometricUnavailable: "Aucune empreinte compatible ou aucun verrouillage sécurisé disponible.", biometricAuthFailed: "Échec de l’authentification. Réessayez.", biometricBridgeError: "L’authentification sécurisée est indisponible."
  }
};

let language = "fa";
let savedServerUrl = "";
function setLanguage(next) {
  language = Object.prototype.hasOwnProperty.call(messages, next) ? next : "fa";
  const rtl = language === "fa";
  document.documentElement.lang = language;
  document.title = messages[language].pageTitle;
  input.placeholder = messages[language].urlPlaceholder;
  document.documentElement.dir = rtl ? "rtl" : "ltr";
  languagePicker.value = language;
  document.querySelectorAll("[data-i18n]").forEach((element) => {
    const key = element.dataset.i18n;
    if (messages[language][key]) element.textContent = messages[language][key];
  });
  document.querySelector("#language").setAttribute("aria-label", messages[language].languageLabel);
  try { window.localStorage.setItem(LANGUAGE_KEY, language); } catch { /* Optional preference. */ }
}

try {
  const savedLanguage = window.localStorage.getItem(LANGUAGE_KEY);
  setLanguage(savedLanguage || "fa");
  savedServerUrl = window.localStorage.getItem(STORAGE_KEY) || "";
  if (savedServerUrl) {
    input.value = savedServerUrl;
    status.textContent = messages[language].savedStatus;
  }
} catch {
  setLanguage("fa");
  status.textContent = messages[language].initialStatus;
}

function handleLanguageChange(event) {
  const wasSaved = Boolean(input.value.trim());
  setLanguage(event.target.value);
  if (wasSaved) status.textContent = messages[language].savedStatus;
}
languagePicker.addEventListener("change", handleLanguageChange);
// Some Android WebView versions dispatch input before change for native selects.
languagePicker.addEventListener("input", handleLanguageChange);


function renderUpdateStatus(result) {
  const state = result?.state || "unknown";
  updateInstallButton.hidden = state !== "verified";
  if (state === "verified") updateStatus.textContent = messages[language].updateReady;
  else if (state === "downloading") updateStatus.textContent = messages[language].updateDownloading;
  else if (state === "installed") updateStatus.textContent = messages[language].updateInstalled;
  else if (state === "up_to_date") updateStatus.textContent = messages[language].updateUpToDate;
  else updateStatus.textContent = messages[language].updateError;
  return state;
}

function stopUpdatePolling() {
  if (updatePollTimer !== null) {
    window.clearInterval(updatePollTimer);
    updatePollTimer = null;
  }
}

function startUpdatePolling() {
  stopUpdatePolling();
  updatePollTimer = window.setInterval(async () => {
    try {
      const invoke = window.__TAURI__?.core?.invoke;
      if (typeof invoke !== "function") return stopUpdatePolling();
      const result = await invoke("plugin:hes-updater|get_update_status");
      const state = renderUpdateStatus(result);
      if (state !== "downloading") stopUpdatePolling();
    } catch {
      stopUpdatePolling();
    }
  }, 5000);
}

async function checkForUpdates({ automatic = false } = {}) {
  if (!isAndroidApp) return false;
  updatePanel.hidden = false;
  updateCheckButton.disabled = true;
  updateStatus.textContent = messages[language].updateChecking;
  try {
    const invoke = window.__TAURI__?.core?.invoke;
    if (typeof invoke !== "function") throw new Error(messages[language].bridgeError);
    const result = await invoke("plugin:hes-updater|check_for_update");
    const state = renderUpdateStatus(result);
    if (state === "downloading") startUpdatePolling();
    else stopUpdatePolling();
    return state === "verified";
  } catch (error) {
    const message = error instanceof Error ? error.message : "";
    updateInstallButton.hidden = true;
    updateStatus.textContent = /not configured/i.test(message)
      ? messages[language].updateDisabled
      : (automatic ? messages[language].updateError : messages[language].updateError + " " + message);
    return false;
  } finally {
    updateCheckButton.disabled = false;
  }
}

updatePanel.hidden = !isAndroidApp;
biometricLockPanel.hidden = true;
biometricSettingsPanel.hidden = !isAndroidApp;
if (isAndroidApp) {
  button.disabled = true;
  connectCard.hidden = true;
}
if (isAndroidApp) {
  updateCheckButton.addEventListener("click", () => checkForUpdates());
  updateInstallButton.addEventListener("click", async () => {
    updateInstallButton.disabled = true;
    try {
      const invoke = window.__TAURI__?.core?.invoke;
      if (typeof invoke !== "function") throw new Error(messages[language].bridgeError);
      const result = await invoke("plugin:hes-updater|install_update");
      if (result?.state === "permission_required") {
        updateStatus.textContent = messages[language].updatePermission;
      } else {
        updateStatus.textContent = messages[language].updateInstaller;
      }
    } catch (error) {
      updateStatus.textContent = error instanceof Error ? error.message : messages[language].updateError;
    } finally {
      updateInstallButton.disabled = false;
    }
  });
}
const updaterStartup = isAndroidApp
  ? checkForUpdates({ automatic: true })
  : Promise.resolve(false);

async function connectToServer(rawAddress, { automatic = false } = {}) {
  status.textContent = messages[language].connecting;
  button.disabled = true;
  try {
    const serverUrl = normalizeApprovedServerOrigin(rawAddress);
    const invoke = window.__TAURI__?.core?.invoke;
    if (typeof invoke !== "function") throw new Error(messages[language].bridgeError);
    try { window.localStorage.setItem(STORAGE_KEY, serverUrl); } catch { /* Continue this connection if storage is unavailable. */ }
    savedServerUrl = serverUrl;
    await invoke("connect_to_server", { serverUrl });
    status.textContent = messages[language].navigationPending;
    window.setTimeout(() => {
      const current = new URL(window.location.href);
      if (current.protocol === "tauri:" || current.hostname === "tauri.localhost") {
        status.textContent = messages[language].navigationTimeout;
        button.disabled = false;
      }
    }, 12000);
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : messages[language].connectionError;
    button.disabled = false;
    if (automatic) input.focus();
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  await connectToServer(input.value);
});

function renderBiometricState(state) {
  biometricEnableButton.hidden = Boolean(state.enabled);
  biometricDisableButton.hidden = !state.enabled;
  biometricEnableButton.disabled = !state.available;
  if (state.enabled) biometricSettingsStatus.textContent = messages[language].biometricEnabled;
  else if (!state.available) biometricSettingsStatus.textContent = messages[language].biometricUnavailable;
  else biometricSettingsStatus.textContent = messages[language].biometricDisabled;
}

async function startAfterBiometricGate() {
  const updateReady = await updaterStartup;
  if (savedServerUrl) {
    if (updateReady) {
      button.disabled = false;
      status.textContent = messages[language].updateReady;
      return;
    }
    queueMicrotask(() => connectToServer(savedServerUrl, { automatic: true }));
  } else {
    button.disabled = false;
  }
}

async function initializeBiometricGate() {
  if (!isAndroidApp) return true;
  try {
    const invoke = window.__TAURI__?.core?.invoke;
    if (typeof invoke !== "function") throw new Error(messages[language].biometricBridgeError);
    const state = await invoke("plugin:hes-updater|get_biometric_state");
    renderBiometricState(state);
    if (state.enabled) {
      connectCard.hidden = true;
      updatePanel.hidden = true;
      biometricSettingsPanel.hidden = true;
      biometricLockPanel.hidden = false;
      biometricLockStatus.textContent = messages[language].biometricLockPrompt;
      return false;
    }
    connectCard.hidden = false;
    updatePanel.hidden = false;
    biometricSettingsPanel.hidden = false;
    return true;
  } catch (error) {
    connectCard.hidden = true;
    updatePanel.hidden = true;
    biometricSettingsPanel.hidden = true;
    biometricLockPanel.hidden = false;
    biometricLockStatus.textContent = error instanceof Error
      ? error.message
      : messages[language].biometricBridgeError;
    biometricUnlockButton.disabled = true;
    return false;
  }
}

async function runBiometricAction(action) {
  const activeButton = action === "unlock" ? biometricUnlockButton
    : action === "enable" ? biometricEnableButton : biometricDisableButton;
  activeButton.disabled = true;
  try {
    const invoke = window.__TAURI__?.core?.invoke;
    if (typeof invoke !== "function") throw new Error(messages[language].biometricBridgeError);
    const result = await invoke("plugin:hes-updater|authenticate_biometric", { action });
    if (action === "unlock") {
      biometricLockPanel.hidden = true;
      connectCard.hidden = false;
      updatePanel.hidden = false;
      biometricSettingsPanel.hidden = false;
      renderBiometricState({ available: true, enabled: true });
      await startAfterBiometricGate();
      return;
    }
    renderBiometricState({ available: true, enabled: Boolean(result.enabled) });
  } catch (error) {
    const message = error instanceof Error ? error.message : messages[language].biometricAuthFailed;
    if (action === "unlock") biometricLockStatus.textContent = message;
    else biometricSettingsStatus.textContent = message;
  } finally {
    activeButton.disabled = false;
  }
}

if (isAndroidApp) {
  biometricUnlockButton.addEventListener("click", () => runBiometricAction("unlock"));
  biometricEnableButton.addEventListener("click", () => runBiometricAction("enable"));
  biometricDisableButton.addEventListener("click", () => runBiometricAction("disable"));
}

// Never auto-connect until the local biometric gate has allowed this session.
initializeBiometricGate().then((unlocked) => {
  if (unlocked) return startAfterBiometricGate();
});

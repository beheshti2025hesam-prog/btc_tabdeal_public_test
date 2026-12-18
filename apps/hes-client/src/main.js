import { normalizeApprovedServerOrigin } from "./url-policy.mjs";

const form = document.querySelector("#connect-form");
const input = document.querySelector("#server-url");
const status = document.querySelector("#status");
const button = document.querySelector("#connect-button");
const languagePicker = document.querySelector("#language");
const STORAGE_KEY = "hes.client.server-origin";
const LANGUAGE_KEY = "hes.client.language";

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
    navigationTimeout: "فرمان اتصال اجرا شد، اما صفحه HES باز نشد. اتصال شبکه یا گزارش خطای برنامه را بررسی می‌کنیم."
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
    navigationTimeout: "The connection command ran, but the HES page did not open. Check network access or app diagnostics."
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
    navigationTimeout: "Der Verbindungsbefehl wurde ausgeführt, aber die HES-Seite wurde nicht geöffnet. Netzwerk oder App-Diagnose prüfen."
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
    navigationTimeout: "La commande a été exécutée, mais la page HES ne s’est pas ouverte. Vérifiez le réseau ou le diagnostic de l’application."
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

// Each installation remembers its own non-secret HTTPS origin and reconnects
// automatically. The gateway asks for its password only on first use of a device.
if (savedServerUrl) {
  button.disabled = true;
  status.textContent = messages[language].connecting;
  queueMicrotask(() => connectToServer(savedServerUrl, { automatic: true }));
}

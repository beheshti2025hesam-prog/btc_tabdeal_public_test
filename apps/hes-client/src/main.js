const form = document.querySelector("#connect-form");
const input = document.querySelector("#server-url");
const status = document.querySelector("#status");
const button = document.querySelector("#connect-button");
const languagePicker = document.querySelector("#language");
const STORAGE_KEY = "hes.client.server-origin";
const LANGUAGE_KEY = "hes.client.language";
const APPROVED_HES_HOST = "hes-app.tail27d155.ts.net";

const messages = {
  fa: {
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
    connectionError: "شروع اتصال ممکن نشد."
  },
  en: {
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
    connectionError: "Connection could not be started."
  },
  de: {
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
    connectionError: "Die Verbindung konnte nicht gestartet werden."
  },
  fr: {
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
    connectionError: "La connexion n’a pas pu démarrer."
  }
};

let language = "fa";
function setLanguage(next) {
  language = Object.prototype.hasOwnProperty.call(messages, next) ? next : "fa";
  const rtl = language === "fa";
  document.documentElement.lang = language;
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
  const savedServer = window.localStorage.getItem(STORAGE_KEY);
  if (savedServer) {
    input.value = savedServer;
    status.textContent = messages[language].savedStatus;
  }
} catch {
  setLanguage("fa");
  status.textContent = messages[language].initialStatus;
}

languagePicker.addEventListener("change", (event) => {
  const wasSaved = Boolean(input.value.trim());
  setLanguage(event.target.value);
  if (wasSaved) status.textContent = messages[language].savedStatus;
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  status.textContent = "";
  button.disabled = true;

  try {
    const parsed = new URL(input.value.trim());
    if (parsed.protocol !== "https:" || parsed.hostname.toLowerCase() !== APPROVED_HES_HOST ||
        parsed.username || parsed.password || parsed.search || parsed.hash ||
        (parsed.pathname !== "/" && parsed.pathname !== "") ||
        (parsed.port && parsed.port !== "8443")) {
      throw new Error(messages[language].urlError);
    }

    const serverUrl = parsed.origin;
    const invoke = window.__TAURI__?.core?.invoke;
    if (typeof invoke !== "function") {
      throw new Error(messages[language].bridgeError);
    }

    try {
      // Save on the local bootstrap origin before native navigation changes the webview origin.
      window.localStorage.setItem(STORAGE_KEY, serverUrl);
    } catch {
      // The address is non-secret; failure to persist must not block this connection.
    }
    await invoke("connect_to_server", { serverUrl });
  } catch (error) {
    status.textContent = error instanceof Error ? error.message : messages[language].connectionError;
    button.disabled = false;
  }
});

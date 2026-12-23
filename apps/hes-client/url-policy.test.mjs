import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { existsSync, readFileSync, writeFileSync, unlinkSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { normalizeApprovedServerOrigin } from "./src/url-policy.mjs";

const appRoot = dirname(fileURLToPath(import.meta.url));
const host = "hes-app.tail27d155.ts.net";

test("accepts the approved host on standard HTTPS", () => {
  assert.equal(normalizeApprovedServerOrigin("https://" + host), "https://" + host);
  assert.equal(normalizeApprovedServerOrigin("https://" + host + ":443/"), "https://" + host);
});

test("accepts the approved Funnel HTTPS port", () => {
  assert.equal(normalizeApprovedServerOrigin("https://" + host + ":8443"), "https://" + host + ":8443");
});

test("rejects unapproved hosts and DNS aliases", () => {
  for (const value of [
    "https://attacker.example",
    "https://hes-app.tail27d155.ts.net.evil.example",
    "https://hes-app.tail27d155.ts.net.",
  ]) assert.throws(() => normalizeApprovedServerOrigin(value));
});

test("rejects unsafe schemes, ports, credentials and URL components", () => {
  for (const value of [
    "http://" + host,
    "https://" + host + ":9443",
    "https://user:pass@" + host,
    "https://" + host + "/dashboard",
    "https://" + host + "/?token=secret",
    "https://" + host + "/#fragment",
  ]) assert.throws(() => normalizeApprovedServerOrigin(value));
});

test("Tauri frontend packages every local import and HTML asset", () => {
  const sourceDir = resolve(appRoot, "src");
  const tauriConfig = JSON.parse(readFileSync(resolve(appRoot, "src-tauri/tauri.conf.json"), "utf8"));
  assert.equal(tauriConfig.build.frontendDist, "../src");
  const main = readFileSync(resolve(sourceDir, "main.js"), "utf8");
  const imports = [...main.matchAll(/from\s+["'](\.\/[^"']+)["']/g)].map((match) => match[1]);
  assert.ok(imports.length > 0, "main.js must declare its local dependencies");
  for (const specifier of imports) {
    assert.ok(existsSync(resolve(sourceDir, specifier)), "missing packaged module: " + specifier);
  }

  const html = readFileSync(resolve(sourceDir, "index.html"), "utf8");
  const localAssets = [...html.matchAll(/(?:src|href)=["']\.\/([^"']+)["']/g)].map((match) => match[1]);
  assert.ok(localAssets.includes("main.js"));
  assert.ok(localAssets.includes("style.css"));
  assert.ok(localAssets.includes("hes-official-logo.svg"));
  for (const asset of localAssets) {
    assert.ok(existsSync(resolve(sourceDir, asset)), "missing packaged frontend asset: " + asset);
  }
});

test("bootstrap and dashboard use the same official HES logo bytes", () => {
  const logo = readFileSync(resolve(appRoot, "src/hes-official-logo.png"));
  const sha256 = createHash("sha256").update(logo).digest("hex");
  assert.equal(sha256, "823a499332d81205d7018a29dc9dab40f272c9807c77e192c52dc2aeb137c39d");
  const frontendSvg = readFileSync(resolve(appRoot, "src/hes-official-logo.svg"), "utf8");
  const dashboardSvg = readFileSync(resolve(appRoot, "../../web/static/hes-mark.svg"), "utf8");
  const embedded = /href="data:image\/png;base64,([A-Za-z0-9+/=]+)"/;
  assert.equal(Buffer.from(frontendSvg.match(embedded)[1], "base64").toString("hex"),
    Buffer.from(logo).toString("hex"));
  assert.equal(Buffer.from(dashboardSvg.match(embedded)[1], "base64").toString("hex"),
    Buffer.from(logo).toString("hex"));
  const html = readFileSync(resolve(appRoot, "src/index.html"), "utf8");
  assert.match(html, /src="\.\/hes-official-logo\.svg"/);
});

test("launcher icon uses the official interwoven HES mark", () => {
  const icon = readFileSync(resolve(appRoot, "assets/hes-app-icon.svg"), "utf8");
  const workflow = readFileSync(resolve(appRoot, "../../.github/workflows/hes-client-build.yml"), "utf8");
  assert.match(workflow, /tauri icon assets\/hes-app-icon\.svg/);
  const androidJob = workflow.slice(workflow.indexOf("  android-build:"));
  const androidInit = androidJob.indexOf("run: tauri android init --ci");
  const androidIconGeneration = androidJob.indexOf("run: tauri icon assets/hes-app-icon.svg");
  assert.ok(androidInit >= 0 && androidIconGeneration > androidInit, "Android icons must be regenerated after Android project initialization");
  assert.match(androidJob, /EXPECTED_ICON_SHA/);
  assert.match(icon, /<title id="title">HES monogram<\/title>/);
  assert.match(icon, /fill="#0d1626"/);
  assert.match(icon, /<circle cx="256" cy="256" r="256"/);
  assert.match(icon, /clipPath id="icon-circle"/);
  assert.match(icon, /clip-path="url\(#icon-circle\)"/);
  const logo = readFileSync(resolve(appRoot, "src/hes-official-logo.png"));
  const embedded = /href="data:image\/png;base64,([A-Za-z0-9+/=]+)"/;
  assert.equal(Buffer.from(icon.match(embedded)[1], "base64").toString("hex"),
    Buffer.from(logo).toString("hex"));
});


test("bootstrap wires language selection and secure connection submission", async () => {
  const previousWindow = globalThis.window;
  const previousDocument = globalThis.document;
  const handlers = {};
  const makeElement = (key = "") => ({
    dataset: key ? { i18n: key } : {},
    textContent: "",
    value: "",
    placeholder: "",
    disabled: false,
    attributes: {},
    addEventListener(name, callback) { handlers[name] = callback; },
    setAttribute(name, value) { this.attributes[name] = value; },
  });
  const form = makeElement();
  const input = makeElement();
  const status = makeElement("initialStatus");
  const button = makeElement();
  const language = makeElement();
  const translatedKeys = [
    "subtitle", "languageLabel", "eyebrow", "title", "intro", "addressLabel",
    "connect", "initialStatus", "security", "boundary", "footer1", "footer2",
  ];
  const translated = translatedKeys.map((key) => makeElement(key));
  const elements = new Map([
    ["#connect-form", form],
    ["#server-url", input],
    ["#status", status],
    ["#connect-button", button],
    ["#language", language],
    ["#update-panel", makeElement()],
    ["#update-status", makeElement()],
    ["#update-check-button", makeElement()],
    ["#update-install-button", makeElement()],
    ["#biometric-lock", makeElement()],
    ["#biometric-lock-status", makeElement()],
    ["#biometric-unlock-button", makeElement()],
    ["#biometric-settings", makeElement()],
    ["#biometric-settings-status", makeElement()],
    ["#biometric-enable-button", makeElement()],
    ["#biometric-disable-button", makeElement()],
    [".connect-card", makeElement()],
  ]);
  const documentMock = {
    title: "",
    documentElement: { lang: "", dir: "" },
    querySelector(selector) { return elements.get(selector); },
    querySelectorAll(selector) { return selector === "[data-i18n]" ? [...translated, status] : []; },
  };
  const storage = new Map();
  const invokeCalls = [];
  const windowMock = {
    localStorage: {
      getItem(key) { return storage.get(key) ?? null; },
      setItem(key, value) { storage.set(key, value); },
    },
    __TAURI__: {
      core: {
        async invoke(name, args) {
          invokeCalls.push({ name, args });
          return undefined;
        },
      },
    },
    location: { href: "tauri://localhost/index.html" },
    setTimeout() { return 1; },
  };

  globalThis.document = documentMock;
  globalThis.window = windowMock;
  try {
    const temporaryModule = resolve(appRoot, "src/main.flow-test.mjs");
    writeFileSync(temporaryModule, readFileSync(resolve(appRoot, "src/main.js"), "utf8"));
    try {
      await import(new URL("./src/main.flow-test.mjs?flow-test", import.meta.url));
    } finally {
      unlinkSync(temporaryModule);
    }

    language.value = "de";
    handlers.change({ target: language });
    assert.equal(documentMock.documentElement.lang, "de");
    assert.equal(documentMock.documentElement.dir, "ltr");
    assert.equal(translated.find((item) => item.dataset.i18n === "title").textContent, "Mit HES verbinden");

    input.value = "https://hes-app.tail27d155.ts.net:8443";
    let prevented = false;
    await handlers.submit({ preventDefault() { prevented = true; } });
    assert.equal(prevented, true);
    assert.deepEqual(invokeCalls[0], {
      name: "connect_to_server",
      args: { serverUrl: "https://hes-app.tail27d155.ts.net:8443" },
    });
    assert.match(status.textContent, /HES-Seite wird geöffnet/);
    assert.equal(button.disabled, true);
    assert.equal(storage.get("hes.client.server-origin"), "https://hes-app.tail27d155.ts.net:8443");

    input.value = "https://attacker.example";
    button.disabled = false;
    await handlers.submit({ preventDefault() {} });
    assert.equal(invokeCalls.length, 1);
    assert.equal(button.disabled, false);
    assert.match(status.textContent, /approved HES HTTPS origin/);
    const bootstrap = readFileSync(resolve(appRoot, "src/main.js"), "utf8");
    assert.match(bootstrap, /queueMicrotask/);
    assert.ok(bootstrap.includes("window.localStorage.getItem(STORAGE_KEY)"));
    storage.set("hes.client.server-origin", "https://" + host + ":8443");
    const autoModule = resolve(appRoot, "src/main.flow-test.mjs");
    writeFileSync(autoModule, readFileSync(resolve(appRoot, "src/main.js"), "utf8"));
    try {
      await import(new URL("./src/main.flow-test.mjs?auto-connect", import.meta.url));
      await new Promise((resolvePromise) => setImmediate(resolvePromise));
    } finally {
      unlinkSync(autoModule);
    }
    assert.equal(invokeCalls.length, 2, "saved server origin reconnects automatically on app launch");
    assert.equal(invokeCalls[1].args.serverUrl, "https://" + host + ":8443");
  } finally {
    if (previousWindow === undefined) delete globalThis.window;
    else globalThis.window = previousWindow;
    if (previousDocument === undefined) delete globalThis.document;
    else globalThis.document = previousDocument;
  }
});

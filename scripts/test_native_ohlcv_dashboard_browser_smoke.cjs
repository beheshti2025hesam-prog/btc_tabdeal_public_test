const assert = require("node:assert/strict");
const { chromium } = require("playwright");
const dashboardBaseUrl = process.env.HES_DASHBOARD_SMOKE_BASE_URL || "http://127.0.0.1:8765";

function gridTrackCount(value) {
  let depth = 0, count = 0, inTrack = false;
  for (const char of String(value).trim()) {
    if (char === "(") depth++;
    else if (char === ")") depth--;
    if (/\\s/.test(char) && depth === 0) {
      if (inTrack) count++;
      inTrack = false;
    } else {
      inTrack = true;
    }
  }
  return count + (inTrack ? 1 : 0);
}

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, locale: "en-US" });
    const newsLocales = {
      en: {
        labels: { title: "AI interpretation & economic learning", what: "What happened?", why: "Why does it matter?", market: "Target market context", scope: "Relevance scope", effect: "Potential market effect", channel: "Transmission channel", horizon: "Time horizon", monitor: "What to monitor", education: "Learning point", uncertainty: "Uncertainty and limits", disclaimer: "Disclaimer" },
        what_happened: "Source headline: Bitcoin <img src=x onerror=window.__newsXss=1>",
        why_it_matters: "ETF flows can change demand expectations.",
        affected_market: "Crypto market · BTCUSDT · gateio",
        relevance_scope: "Direct symbol match",
        potential_effect: "Mixed or unknown",
        transmission_channel: "Supply, demand and capital flows",
        time_horizon: "Cannot be established from current evidence",
        what_to_monitor: "ETF flows, price and volume",
        educational_concept: "Capital flows",
        uncertainty: "Headline sentiment alone does not establish price direction.",
        disclaimer: "Educational context only."
      },
      de: {
        labels: { title: "KI-Einordnung & Wirtschaftswissen", what: "Was ist passiert?", why: "Warum ist das wichtig?", market: "Kontext des Zielmarkts", scope: "Umfang des Marktbezugs", effect: "Mögliche Marktwirkung", channel: "Wirkungskanal", horizon: "Zeithorizont", monitor: "Was sollte beobachtet werden?", education: "Lernhinweis", uncertainty: "Unsicherheiten und Grenzen", disclaimer: "Hinweis" },
        what_happened: "Originalüberschrift: Bitcoin <img src=x onerror=window.__newsXss=1>",
        why_it_matters: "ETF-Zuflüsse können die Nachfrageerwartungen verändern.",
        affected_market: "Kryptomarkt · BTCUSDT · gateio",
        relevance_scope: "Direkter Symboltreffer",
        potential_effect: "Gemischt oder unklar",
        transmission_channel: "Angebot, Nachfrage und Kapitalflüsse",
        time_horizon: "Aus den aktuellen Belegen nicht bestimmbar",
        what_to_monitor: "ETF-Zuflüsse, Preis und Volumen",
        educational_concept: "Kapitalflüsse",
        uncertainty: "Die Stimmung der Überschrift allein belegt keine Kursrichtung.",
        disclaimer: "Nur zu Informations- und Bildungszwecken."
      },
      fa: {
        labels: { title: "تفسیر هوش مصنوعی و آموزش اقتصادی", what: "چه اتفاقی افتاده؟", why: "چرا اهمیت دارد؟", market: "زمینه بازار هدف", scope: "دامنه ارتباط خبر", effect: "اثر احتمالی بر بازار", channel: "مسیر اثرگذاری", horizon: "افق زمانی", monitor: "چه چیزی را دنبال کنیم؟", education: "نکته آموزشی", uncertainty: "ابهام‌ها و محدودیت‌ها", disclaimer: "توضیح" },
        what_happened: "تیتر منبع: Bitcoin <img src=x onerror=window.__newsXss=1>",
        why_it_matters: "جریان ETF می‌تواند انتظارات تقاضا را تغییر دهد.",
        affected_market: "بازار رمزارز · BTCUSDT · gateio",
        relevance_scope: "ارتباط مستقیم با نماد",
        potential_effect: "مختلط یا نامشخص",
        transmission_channel: "عرضه، تقاضا و جریان سرمایه",
        time_horizon: "از شواهد فعلی قابل تعیین نیست",
        what_to_monitor: "جریان ETF، قیمت و حجم",
        educational_concept: "جریان سرمایه",
        uncertainty: "احساس تیتر به‌تنهایی جهت قیمت را ثابت نمی‌کند.",
        disclaimer: "این محتوا صرفاً آموزشی است."
      },
      fr: {
        labels: { title: "Interprétation IA et pédagogie économique", what: "Que s'est-il passé ?", why: "Pourquoi est-ce important ?", market: "Contexte du marché cible", scope: "Portée de la pertinence", effect: "Effet potentiel sur le marché", channel: "Mécanisme de transmission", horizon: "Horizon temporel", monitor: "Éléments à surveiller", education: "Point pédagogique", uncertainty: "Incertitudes et limites", disclaimer: "Avertissement" },
        what_happened: "Titre de la source : Bitcoin <img src=x onerror=window.__newsXss=1>",
        why_it_matters: "Les flux des ETF peuvent modifier les anticipations de demande.",
        affected_market: "Marché des cryptomonnaies · BTCUSDT · gateio",
        relevance_scope: "Correspondance directe du symbole",
        potential_effect: "Mitigé ou indéterminé",
        transmission_channel: "Offre, demande et flux de capitaux",
        time_horizon: "Impossible à déterminer avec les éléments actuels",
        what_to_monitor: "Flux des ETF, prix et volumes",
        educational_concept: "Flux de capitaux",
        uncertainty: "Le ton du titre ne suffit pas à établir une direction des prix.",
        disclaimer: "Contexte pédagogique uniquement."
      }
    };
    const newsFixture = {
      schema: "hes.news_monitor_snapshot.v1",
      schema_version: "hes.news_monitor_snapshot.v1",
      monitor: { status: "OK", source_profile_status: "complete", last_poll_at: new Date().toISOString(), source_health: [] },
      brief: {
        schema_version: "hes.news_brief.v1",
        headline: "1 test news item",
        mother_agent_summary: "Browser fixture only",
        veto_flags: [],
        provenance: {},
        findings: [
          { item_id: "browser-news-1", title: "Bitcoin <img src=x onerror=window.__newsXss=1>", source: "Browser fixture", published_at: "2026-11-14T07:00:00Z", impact: 0.8, relevance: 0.95, freshness: "fresh", interpretation: { schema_version: "hes.news_item_interpretation.v1", localized: newsLocales } },
          { item_id: "browser-news-incomplete", title: "Incomplete translation fixture", source: "Browser fixture", published_at: "2026-11-14T07:00:00Z", impact: 0.2, relevance: 0.6, freshness: "fresh", interpretation: { schema_version: "hes.news_item_interpretation.v1", localized: { en: { labels: { title: "Incomplete" }, what_happened: "Partial" } } } }
        ]
      }
    };
    await page.route("**/api/news", async route => route.fulfill({
      status: 200, contentType: "application/json", body: JSON.stringify(newsFixture)
    }));
    let candlePayload = null;
    const candlePayloads = {};
    let strategyV2Payload = null;
    let strategyV2StatusCode = null;
    const apiContractResponses = {};
    let externalChartCdnRequested = false;
    let directMarketDataRequest = false;
    let chartAssetResponse = null;
    const localImageResponses = {};
    const consoleErrors = [];
    const pageErrors = [];
    const requestFailures = [];
    page.on("console", message => { if (message.type() === "error") consoleErrors.push(message.text()); });
    page.on("pageerror", error => pageErrors.push(String(error.stack || error)));
    page.on("requestfailed", request => requestFailures.push({ url: request.url(), failure: request.failure()?.errorText || "unknown" }));

    page.on("request", request => {
      const url = request.url();
      if (url.startsWith("https://unpkg.com/") || url.startsWith("https://cdn.jsdelivr.net/")) {
        externalChartCdnRequested = true;
      }
      if (url.startsWith("https://api.gateio.ws/") || url.startsWith("https://api.binance.com/") ||
          url.startsWith("https://data-api.binance.vision/")) {
        directMarketDataRequest = true;
      }
    });
    page.on("response", async response => {
      try {
        const responseUrl = new URL(response.url());
        if (responseUrl.pathname === "/static/third_party/lightweight-charts/5.0.8/lightweight-charts.standalone.production.js") {
          chartAssetResponse = { status: response.status(), content_type: response.headers()["content-type"] || null };
        }
        const responseContentType = response.headers()["content-type"] || "";
        if (responseUrl.pathname.startsWith("/static/") && responseContentType.startsWith("image/")) {
          localImageResponses[responseUrl.pathname] = {
            status: response.status(),
            content_type: responseContentType,
          };
        }
        const url = new URL(response.url());
        if (url.pathname.startsWith("/api/")) {
          const body = await response.json();
          apiContractResponses[url.pathname] = {
            ...body,
            http_status: response.status(),
          };
          if (url.pathname === "/api/candles" && response.status() === 200 &&
              Array.isArray(body.candles) && body.candles.length) {
            candlePayload = body;
            candlePayloads[body.interval] = body;
          }
          if (url.pathname === "/api/strategy-v2" && [200, 503].includes(response.status())) {
            strategyV2StatusCode = response.status();
            strategyV2Payload = body;
          }
        }
      } catch (_) {}
    });

    await page.goto(dashboardBaseUrl + "/", { waitUntil: "domcontentloaded", timeout: 30000 });
    try {
      await page.waitForFunction(() => {
        const message = document.querySelector("#message")?.textContent || "";
        return message.startsWith("VALIDATED") || message.startsWith("FAIL CLOSED");
      }, null, { timeout: 30000 });
    } catch (error) {
      const diagnostics = await Promise.race([
        page.evaluate(() => ({
          message: document.querySelector("#message")?.textContent || null,
          chartLibraryLoaded: typeof LightweightCharts !== "undefined",
          chartElement: !!document.querySelector("#chart"),
          scriptStates: [...document.scripts].map(script => ({
            src: script.src || "inline",
            loaded: !script.src || script.dataset.loaded === "true"
          }))
        })),
        new Promise(resolve => setTimeout(() => resolve({ page_unresponsive: true }), 5000))
      ]);
      await page.screenshot({
        path: "artifacts/native-ohlcv-dashboard-browser-smoke.png",
        fullPage: true,
        timeout: 5000
      }).catch(error => { diagnostics.screenshotError = String(error); });
      require("node:fs").writeFileSync(
        "artifacts/native-ohlcv-dashboard-browser-smoke.json",
        JSON.stringify({ schema_version: 1, status: "FAIL_READINESS_TIMEOUT", diagnostics, consoleErrors, pageErrors, requestFailures, candlePayloadObserved: !!candlePayload, strategyV2StatusCode, chartAssetResponse }, null, 2) + "\n"
      );
      throw new Error("dashboard readiness timeout: " + JSON.stringify({ diagnostics, consoleErrors, pageErrors, requestFailures, candlePayloadObserved: !!candlePayload, strategyV2StatusCode, chartAssetResponse, cause: String(error) }));
    }
    const readinessMessage = await page.locator("#message").textContent();
    assert.ok(readinessMessage.startsWith("VALIDATED"), "dashboard failed closed before chart acceptance: " + JSON.stringify({ readinessMessage, consoleErrors, pageErrors, requestFailures, candlePayloadObserved: !!candlePayload, strategyV2StatusCode, chartAssetResponse }));
    await page.waitForFunction(() => {
      const canvas = document.querySelector("#chart canvas");
      return !!canvas && canvas.getBoundingClientRect().width > 100 && canvas.getBoundingClientRect().height > 100;
    }, null, { timeout: 15000 });
    assert.deepEqual(await page.evaluate(() => window.HESPages?.pages), ["market", "analysis", "ai", "journal", "news", "docs", "safety"]);
    assert.equal(await page.locator(".app-page[data-page=market] .page-title").textContent(), "Market Overview");
    assert.equal(await page.locator(".section-nav a[data-page=market] > span").first().getAttribute("class"), "nav-icon");
    const marketOrder = await page.locator("#marketPanel").evaluate(panel => {
      const children = [...panel.children];
      return {
        title: children.findIndex(node => node.id === "marketTitle"),
        chart: children.findIndex(node => node.classList.contains("chart-panel")),
        toolbar: children.findIndex(node => node.classList.contains("toolbar")),
        metrics: children.findIndex(node => node.classList.contains("metrics"))
      };
    });
    assert.ok(marketOrder.title < marketOrder.chart && marketOrder.chart < marketOrder.toolbar && marketOrder.chart < marketOrder.metrics,
      "market workspace must be title-first and chart-first");
    for (const [pageId, visiblePanel] of [["analysis", "precisionEntryPanel"], ["ai", "motherChatPanel"], ["journal", "journalPanel"], ["news", "newsRadarPanel"], ["docs", "documentationPanel"], ["safety", "safetyPanel"]]) {
      await page.locator('.section-nav a[data-page="' + pageId + '"]').click();
      await page.waitForFunction(id => document.querySelector('.app-page[data-page="' + id + '"]')?.hidden === false, pageId);
      assert.equal(await page.locator("#" + visiblePanel).evaluate(el => el.closest(".app-page").hidden), false);
      assert.equal(await page.locator(".app-page[data-page=market]").evaluate(el => el.hidden), true);
    }
    await page.locator('.section-nav a[data-page="market"]').click();
    await page.waitForFunction(() => document.querySelector('.app-page[data-page="market"]')?.hidden === false);
    assert.ok(await page.evaluate(() => document.body.scrollHeight <= window.innerHeight + 1),
      "the dashboard shell must not become one endless document scroll");

    await page.waitForFunction(
      () => document.querySelector("#v2Status")?.textContent && document.querySelector("#v2Status").textContent !== "Checking report…",
      null,
      { timeout: 15000 }
    );
    await page.waitForFunction(
      () => {
        const ids = ["journalStatus", "motherReasons", "newsSummary", "peReasons"];
        return ids.every(id => {
          const value = document.querySelector("#" + id)?.textContent || "";
          return value && !/^(Loading|Verifying|Waiting)/.test(value);
        });
      },
      null,
      { timeout: 30000 }
    );
    await page.waitForFunction(() => document.querySelectorAll("#newsItems .news-interpretation").length === 2, null, { timeout: 10000 });
    assert.equal(await page.locator("#newsItems .news-interpretation").count(), 2, "each news item must have its own interpretation panel");
    assert.equal(await page.locator("#newsItems .news-interpretation summary").first().textContent(), newsLocales.en.labels.title);
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().locator("strong").textContent(), newsLocales.en.labels.what);
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().locator("p").textContent(), newsLocales.en.what_happened);
    assert.equal(await page.locator("#newsItems img").count(), 0, "untrusted headline markup must be rendered as text, not HTML");
    assert.ok((await page.locator("#newsItems").textContent()).includes('<img src=x onerror=window.__newsXss=1>'),
      "the literal source headline must remain visible as escaped text");
    assert.equal(await page.evaluate(() => window.__newsXss || false), false, "news content executed an injected event handler");
    assert.equal(
      await page.locator("#newsItems .news-interpretation").nth(1).locator("p").textContent(),
      "Interpretation unavailable; evidence is insufficient or invalid.",
      "incomplete locale content must fail closed in the panel"
    );
    const fifteenMinutePayload = candlePayload;
    assert.ok(fifteenMinutePayload, "successful /api/candles payload was not observed");
    assert.equal(fifteenMinutePayload.interval, "15m", "15m must remain the default chart interval");
    assert.equal(await page.locator("#interval").inputValue(), "15m");
    assert.ok(candlePayloads["15m"], "15m API batch was not retained");
    assert.ok(strategyV2Payload, "canonical Strategy V2 response was not observed");
    assert.equal(candlePayload.schema, "hes.market_candles_view.v1");
    assert.equal(strategyV2Payload.schema, "hes.strategy_v2_dashboard_view.v1");
    assert.equal(candlePayload.indicators?.status, "READY", "same-batch indicators were not READY");
    assert.equal(candlePayload.indicators?.series_schema, "hes_native_ohlcv_indicator_series_v1");
    assert.equal(apiContractResponses["/api/journal"]?.schema, "hes.trade_journal_view.v1",
      "decision journal API schema must be versioned");
    const motherPayload = apiContractResponses["/api/mother"];
    console.log("MOTHER_RUNTIME_DIAGNOSTICS", JSON.stringify({
      http_status: motherPayload?.http_status,
      status: motherPayload?.status,
      registered_count: motherPayload?.registered_count,
      executed_count: motherPayload?.executed_count,
      executed_specialists: motherPayload?.executed_specialists,
      evaluation_state: motherPayload?.stages?.find(stage => stage.agent === "evaluation")?.state,
      news_status: motherPayload?.news_context?.status,
      witness_verified: motherPayload?.witness?.verified,
      execution_enabled: motherPayload?.execution_enabled,
      orders_placed: motherPayload?.orders_placed,
      reason_codes: motherPayload?.reason_codes,
    }));
    assert.equal(motherPayload?.schema, "hes.mother_runtime_dashboard.v1",
      "Mother API must expose the versioned live-specialist runtime contract");
    assert.equal(motherPayload?.decision, "NO_TRADE", "Mother must fail closed without a fully approved decision");
    assert.notEqual(motherPayload?.status, "BLOCKED_AGENT_ERROR",
      "expected evidence gates must return a structured observation, not an agent exception");
    assert.equal(motherPayload?.registered_count, 7, "Mother must register all seven runtime specialists");
    assert.equal(motherPayload?.executed_count, 7, "all seven runtime specialists must be recorded");
    assert.deepEqual(motherPayload?.executed_specialists, [
      "data_quality", "market_structure", "signal", "confirmation", "risk", "decision", "evaluation"
    ], "Mother must preserve canonical specialist order");
    assert.equal(motherPayload?.witness?.verified, true, "Mother response must carry a verified audit witness");
    assert.equal(motherPayload?.stages?.find(stage => stage.agent === "evaluation")?.state, "OBSERVED",
      "valid journal evaluation must be observed, not an agent error");
    assert.equal(motherPayload?.news_context?.status, "READY",
      "digest-verified multilingual News context must reach Mother");
    assert.equal(motherPayload?.execution_enabled, false, "Mother runtime must never enable live execution");
    assert.equal(motherPayload?.orders_placed, false, "Mother runtime must never place live orders");
    assert.equal(apiContractResponses["/api/precision-entry"]?.schema, "hes_precision_entry_status_v1",
      "Precision Entry API schema must be versioned even when blocked");
    assert.ok(["hes.news_monitor_snapshot.v1", "hes.api_error.v1"].includes(apiContractResponses["/api/news"]?.schema),
      "News API must return a versioned success or error contract");
    assert.ok(candlePayload.candles.length > 0, "source returned no candles");
    assert.equal(strategyV2Payload.decision, "NO_TRADE", "paper-only V2 dashboard must remain NO_TRADE");
    assert.equal(strategyV2Payload.execution_enabled, false, "V2 dashboard must never enable execution");
    assert.equal(strategyV2Payload.orders_placed, false, "V2 dashboard must never place orders");
    if (strategyV2StatusCode === 503) {
      assert.equal(strategyV2Payload.status, "BLOCKED", "missing V2 report/journal must fail closed");
      assert.equal(strategyV2Payload.fail_closed, true, "missing V2 evidence must be explicitly fail-closed");
    } else {
      assert.equal(strategyV2Payload.status, "VERIFIED", "available V2 evidence must validate");
      assert.equal(strategyV2Payload.source, "gateio_public_spot");
      assert.equal(strategyV2Payload.symbol, "BTC_USDT");
    }
    assert.equal(candlePayload.source, "gateio_public_spot");
    assert.equal(candlePayload.status, "ok", "chart must only accept a gap-free market-data batch");
    assert.deepEqual(candlePayload.gaps, [], "chart must only accept a gap-free market-data batch");
    assert.equal(candlePayload.source_reader, "global_market_data_reader_v1");
    assert.equal(candlePayload.source_symbol, "BTC_USDT");
    assert.equal(candlePayload.symbol_mapping_verified, true);
    assert.equal(candlePayload.execution_instrument_mapping_verified, false);
    assert.equal(candlePayload.volume_semantics_contract, "gateio_spot_candlestick_volume_v1");
    assert.equal(candlePayload.trade_count_available, false);
    assert.equal(candlePayload.taker_buy_flow_available, false);
    assert.equal(candlePayload.venue, "gateio");
    assert.equal(candlePayload.execution_enabled, false);
    const logoSrc = await page.locator("img.brand-mark").getAttribute("src");
    assert.ok(typeof logoSrc === "string" && logoSrc.startsWith("/static/"), "HES logo must use a local static asset");
    const logoAssetResponse = localImageResponses[new URL(logoSrc, dashboardBaseUrl).pathname];
    assert.equal(logoAssetResponse?.status, 200, "HES logo asset must be served locally");
    assert.ok((logoAssetResponse?.content_type || "").startsWith("image/"), "HES logo must be served as a local image");
    assert.equal(externalChartCdnRequested, false, "chart must not request a remote CDN");
    assert.equal(directMarketDataRequest, false, "dashboard must read the persisted global feed, not call an exchange REST endpoint");

    const last = candlePayload.candles[candlePayload.candles.length - 1];
    const ui = await page.evaluate(() => ({
      price: document.querySelector("#price").textContent,
      stamp: document.querySelector("#stamp").textContent,
      volume: document.querySelector("#volume").textContent,
      count: document.querySelector("#count").textContent,
      message: document.querySelector("#message").textContent,
      canvas: (() => {
        const c = document.querySelector("#chart canvas");
        const r = c.getBoundingClientRect();
        return { width: r.width, height: r.height };
      })(),
      chartLibraryLoaded: typeof LightweightCharts !== "undefined",
      chartSeriesExists: typeof candleSeries !== "undefined" && !!candleSeries,
      emaOverlayData: typeof emaOverlayData !== "undefined" ? emaOverlayData : null,
      vwapOverlayData: typeof vwapOverlayData !== "undefined" ? vwapOverlayData : null,
      chartIndicatorStatus: document.querySelector("#chartIndicatorStatus")?.textContent || "",
      chartScriptIntegrity: document.querySelector('script[src*="lightweight-charts.standalone.production.js"]')?.integrity || null,
      logo: (() => { const img = document.querySelector(".brand-mark"); return img ? { complete: img.complete, naturalWidth: img.naturalWidth, naturalHeight: img.naturalHeight, src: img.getAttribute("src") } : null; })(),
      bars: typeof bars !== "undefined" ? bars.map(b => ({
        open_time: b.open_time, open: Number(b.open), high: Number(b.high), low: Number(b.low),
        close: Number(b.close), volume: String(b.volume)
      })) : null
    }));

    assert.ok(ui.logo && ui.logo.complete && ui.logo.naturalWidth > 0 && ui.logo.naturalHeight > 0, "HES logo image did not render");

    const languageSelect = page.locator("#languageSelect");
    const motherTitle = page.locator("#motherTitle");
    const decisionHeader = page.locator("#journalPanel thead th").nth(2);
    assert.equal((await motherTitle.textContent()).trim(), "Mother Orchestrator · canonical V2 evidence chain",
      "English canonical Mother heading was altered");
    assert.equal((await decisionHeader.textContent()).trim(), "Decision");
    assert.equal((await page.locator(".chart-overlays-label").textContent()).trim(), "Chart overlays");
    await languageSelect.selectOption("de");
    await page.waitForFunction(() => document.documentElement.lang === "de" &&
      document.querySelector("#motherTitle")?.textContent.includes("kanonische V2-Nachweiskette"));
    assert.equal(await page.locator('.section-nav a[href="#motherPanel"]').textContent(), "Orchestrator");
    assert.equal((await page.locator(".chart-overlays-label").textContent()).trim(), "Chart-Overlays");
    assert.equal((await decisionHeader.textContent()).trim(), "Entscheidung");
    assert.equal(await page.locator("#newsItems .news-interpretation summary").first().textContent(), newsLocales.de.labels.title);
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().locator("strong").textContent(), newsLocales.de.labels.what);
    assert.equal(await page.locator("#newsItems .news-interpretation").nth(1).locator("p").textContent(), "Einordnung nicht verfügbar; Belege sind unzureichend oder ungültig.");
    assert.equal(await page.evaluate(() => localStorage.getItem("hes-dashboard-locale-v1")), "de");
    await languageSelect.selectOption("fa");
    await page.waitForFunction(() => document.documentElement.lang === "fa" && document.documentElement.dir === "rtl");
    assert.equal((await decisionHeader.textContent()).trim(), "تصمیم");
    assert.equal(await page.locator("#newsItems .news-interpretation summary").first().textContent(), newsLocales.fa.labels.title);
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().locator("strong").textContent(), newsLocales.fa.labels.what);
    assert.equal(await page.locator("#newsItems .news-interpretation").nth(1).locator("p").textContent(), "تفسیر در دسترس نیست؛ شواهد کافی یا معتبر وجود ندارد.");
    assert.equal((await page.locator(".chart-overlays-label").textContent()).trim(), "اندیکاتورهای روی نمودار");
    assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector("#chart")).direction), "ltr",
      "chart canvas must remain LTR under Persian UI");
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().evaluate(el => getComputedStyle(el).direction), "rtl",
      "news education rows must follow the Persian RTL locale");
    await languageSelect.selectOption("fr");
    await page.waitForFunction(() => document.documentElement.lang === "fr" && document.documentElement.dir === "ltr");
    assert.equal((await decisionHeader.textContent()).trim(), "Décision");
    assert.equal(await page.locator("#newsItems .news-interpretation summary").first().textContent(), newsLocales.fr.labels.title);
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().locator("strong").textContent(), newsLocales.fr.labels.what);
    assert.equal(await page.locator("#newsItems .news-interpretation").nth(1).locator("p").textContent(), "Interprétation indisponible ; les éléments sont insuffisants ou invalides.");
    assert.equal((await page.locator(".chart-overlays-label").textContent()).trim(), "Superpositions du graphique");
    await languageSelect.selectOption("en");
    await page.waitForFunction(() => document.documentElement.lang === "en" &&
      document.querySelector("#motherTitle")?.textContent.trim() === "Mother Orchestrator · canonical V2 evidence chain");
    assert.equal(await page.locator('.section-nav a[href="#motherPanel"]').textContent(), "Mother",
      "English Mother navigation label was not restored");
    assert.equal((await decisionHeader.textContent()).trim(), "Decision",
      "English Decision label was not restored after ambiguous translations");
    assert.equal(await page.locator("#newsItems .news-interpretation summary").first().textContent(), newsLocales.en.labels.title);
    await page.setViewportSize({ width: 390, height: 844 });
    const mobileNewsColumns = await page.locator("#newsItems .news-interpretation-row").first().evaluate(el =>
      (getComputedStyle(el).gridTemplateColumns.match(/minmax\([^)]*\)|(?:\d+(?:\.\d+)?px|1fr)/g) || []).length);
    assert.equal(mobileNewsColumns, 1, "news education rows must collapse to one column on mobile");
    await page.setViewportSize({ width: 1440, height: 1000 });
    const desktopNewsColumns = await page.locator("#newsItems .news-interpretation-row").first().evaluate(el =>
      (getComputedStyle(el).gridTemplateColumns.match(/minmax\([^)]*\)|(?:\d+(?:\.\d+)?px|1fr)/g) || []).length);
    assert.equal(desktopNewsColumns, 2, "news education rows must use the two-column desktop layout");
    assert.equal(await page.locator("#newsItems .news-interpretation-row").first().locator("strong").textContent(), newsLocales.en.labels.what);
    assert.equal((await page.locator(".chart-overlays-label").textContent()).trim(), "Chart overlays");
    assert.equal(Number(ui.price.replaceAll(",", "")), Number(last.close), "displayed close differs from latest source candle");
    assert.equal(ui.volume, last.volume, "displayed volume differs from latest source candle");
    assert.equal(ui.count, String(candlePayload.candles.length), "displayed candle count differs from source batch");
    const candlePixels = await page.evaluate(() => {
      const canvases = [...document.querySelectorAll("#chart canvas")];
      let green = 0;
      let red = 0;
      let ema = 0;
      let vwap = 0;
      let sampled = 0;
      for (const canvas of canvases) {
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx || canvas.width === 0 || canvas.height === 0) continue;
        const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
        // Sample every fourth pixel; chart candles use these configured up/down colors.
        for (let p = 0; p < pixels.length; p += 16) {
          const r = pixels[p], g = pixels[p + 1], b = pixels[p + 2], a = pixels[p + 3];
          if (a < 160) continue;
          sampled++;
          if (Math.abs(r - 54) < 35 && Math.abs(g - 201) < 45 && Math.abs(b - 143) < 45) green++;
          if (Math.abs(r - 241) < 35 && Math.abs(g - 107) < 45 && Math.abs(b - 117) < 45) red++;
          if (Math.abs(r - 242) < 30 && Math.abs(g - 191) < 30 && Math.abs(b - 88) < 30) ema++;
          if (Math.abs(r - 86) < 30 && Math.abs(g - 199) < 30 && Math.abs(b - 215) < 30) vwap++;
        }
      }
      return { canvas_count: canvases.length, sampled_pixels: sampled, green_candle_color_pixels: green, red_candle_color_pixels: red, ema_overlay_color_pixels: ema, vwap_overlay_color_pixels: vwap };
    });
    assert.ok(candlePixels.canvas_count > 0, "no chart canvas was rendered");
    const visibleCandlePixelCount = candlePixels.green_candle_color_pixels + candlePixels.red_candle_color_pixels;
    // Preserve diagnostics even when the visual assertion fails, so the CI artifact can show the failure.
    await page.screenshot({ path: "artifacts/native-ohlcv-dashboard-browser-smoke.png", fullPage: true });
    const diagnosticEvidence = {
      schema_version: 1,
      status: visibleCandlePixelCount >= 8 ? "PASS" : "FAIL_VISIBLE_CANDLES",
      source: candlePayload.source,
      source_reader: candlePayload.source_reader,
      source_symbol: candlePayload.source_symbol,
      symbol_mapping_verified: candlePayload.symbol_mapping_verified,
      execution_instrument_mapping_verified: candlePayload.execution_instrument_mapping_verified,
      volume_semantics_contract: candlePayload.volume_semantics_contract,
      trade_count_available: candlePayload.trade_count_available,
      taker_buy_flow_available: candlePayload.taker_buy_flow_available,
      venue: candlePayload.venue,
      symbol: candlePayload.symbol,
      source_symbol: candlePayload.source_symbol,
      symbol_mapping_verified: candlePayload.symbol_mapping_verified,
      interval: candlePayload.interval,
      input_batch_sha256: candlePayload.input_batch_sha256,
      strategy_v2_status_code: strategyV2StatusCode,
      strategy_v2_status: strategyV2Payload.status,
      strategy_v2_decision: strategyV2Payload.decision,
      strategy_v2_source: strategyV2Payload.source || "gateio_public_spot",
      strategy_v2_symbol: strategyV2Payload.symbol || "BTC_USDT",
      strategy_v2_execution_enabled: strategyV2Payload.execution_enabled,
      api_contract_responses: apiContractResponses,
      candle_count: candlePayload.candles.length,
      chart_canvas: ui.canvas,
      chart_library_loaded: ui.chartLibraryLoaded,
      chart_series_exists: ui.chartSeriesExists,
      chart_script_integrity: ui.chartScriptIntegrity,
      chart_asset_response: chartAssetResponse,
      logo_asset_response: logoAssetResponse,
      logo_rendered: !!ui.logo && ui.logo.complete && ui.logo.naturalWidth > 0 && ui.logo.naturalHeight > 0,
      visible_candle_pixels: candlePixels,
      console_errors: consoleErrors,
      page_errors: pageErrors,
      request_failures: requestFailures,
      message: ui.message,
      execution_enabled: false
    };
    require("node:fs").writeFileSync("artifacts/native-ohlcv-dashboard-browser-smoke.json", JSON.stringify(diagnosticEvidence, null, 2) + "\n");
    assert.ok(candlePixels.ema_overlay_color_pixels >= 3 && candlePixels.vwap_overlay_color_pixels >= 3,
      "EMA/VWAP overlay lines are not visibly rendered: " + JSON.stringify(candlePixels));
    assert.ok(
      visibleCandlePixelCount >= 8,
      `candlestick series is not visibly rendered: ${JSON.stringify({ ...candlePixels, chartAssetResponse, chartLibraryLoaded: ui.chartLibraryLoaded, chartSeriesExists: ui.chartSeriesExists, consoleErrors, pageErrors })}`
    );

    assert.ok(ui.bars, "browser could not inspect the dashboard's candle batch");
    assert.equal(ui.bars.length, candlePayload.candles.length, "chart input batch length differs from API batch");
    assert.equal(ui.chartIndicatorStatus.startsWith("READY"), true, "chart indicator overlays did not reach READY");
    assert.deepEqual(ui.emaOverlayData, candlePayload.indicators.ema_series, "EMA overlay differs from the same-batch API series");
    assert.deepEqual(ui.vwapOverlayData, candlePayload.indicators.vwap_series, "VWAP overlay differs from the same-batch API series");
    assert.equal(ui.emaOverlayData.at(-1).time, Math.floor(candlePayload.candles.at(-1).open_time / 1000));
    assert.equal(ui.vwapOverlayData.at(-1).time, Math.floor(candlePayload.candles.at(-1).open_time / 1000));
    await page.locator("#showEma").uncheck();
    assert.equal(await page.evaluate(() => emaLineSeries.options().visible), false, "EMA visibility control did not hide the line");
    await page.locator("#showEma").check();
    assert.equal(await page.evaluate(() => emaLineSeries.options().visible), true, "EMA visibility control did not restore the line");
    for (let i = 0; i < candlePayload.candles.length; i++) {
      const source = candlePayload.candles[i];
      const chart = ui.bars[i];
      assert.equal(chart.open_time, source.open_time, `chart open_time differs at candle ${i}`);
      for (const field of ["open", "high", "low", "close"]) {
        assert.equal(chart[field], Number(source[field]), `chart ${field} differs at candle ${i}`);
      }
      assert.equal(chart.volume, source.volume, `chart volume differs at candle ${i}`);
    }

    const stamp = new Date(last.close_time).toISOString().replace("T", " ").replace(".000Z", " UTC");
    assert.equal(ui.stamp, stamp, "displayed UTC candle time differs from source batch");

    const responsiveViewports = [];
    for (const viewport of [{ width: 390, height: 844 }, { width: 768, height: 1024 }, { width: 1440, height: 1000 }]) {
      await page.setViewportSize(viewport);
      const minimumChartPlotWidth = viewport.width <= 600 ? 200 : viewport.width <= 800 ? 400 : 900;
      try {
        await page.waitForFunction((minimum) => {
          const container = document.querySelector("#chart");
          const canvas = document.querySelector("#chart canvas");
          const rect = canvas?.getBoundingClientRect();
          return !!rect && rect.width > minimum && rect.width <= container.clientWidth + 1 &&
            document.documentElement.scrollWidth <= window.innerWidth + 1;
        }, minimumChartPlotWidth, { timeout: 10000 });
      } catch (error) {
        const diagnostics = await page.evaluate(() => {
          const container = document.querySelector("#chart");
          const canvas = document.querySelector("#chart canvas");
          const rect = canvas?.getBoundingClientRect();
          return {
            viewportWidth: window.innerWidth,
            documentWidth: document.documentElement.scrollWidth,
            bodyWidth: document.body.scrollWidth,
            chartContainerWidth: container?.clientWidth || 0,
            canvasWidth: rect?.width || 0,
            appShellWidth: document.querySelector(".app-shell")?.getBoundingClientRect().width || 0,
            pageHostWidth: document.querySelector(".page-host")?.getBoundingClientRect().width || 0
          };
        });
        throw new Error("responsive chart wait failed: " + JSON.stringify(diagnostics) + "; " + error.message);
      }
      const layout = await page.evaluate(() => {
        const container = document.querySelector("#chart");
        const canvas = document.querySelector("#chart canvas");
        const rect = canvas?.getBoundingClientRect();
        return {
          viewportWidth: window.innerWidth,
          documentWidth: document.documentElement.scrollWidth,
          containerWidth: container.clientWidth,
          chartWidth: rect ? rect.width : 0,
          chartHeight: rect ? rect.height : 0,
          horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1
        };
      });
      assert.ok(layout.chartWidth > minimumChartPlotWidth && layout.chartHeight > 200, "chart is not usable at viewport " + viewport.width + ": " + JSON.stringify(layout));
      assert.ok(layout.chartWidth <= layout.containerWidth + 1, "chart canvas did not resize to its container at viewport " + viewport.width + ": " + JSON.stringify(layout));
      assert.equal(layout.horizontalOverflow, false, "horizontal overflow at viewport " + viewport.width + ": " + JSON.stringify(layout));
      responsiveViewports.push(layout);
    }

    const oneMinuteResponsePromise = page.waitForResponse(response => {
      try {
        const url = new URL(response.url());
        return url.pathname === "/api/candles" && url.searchParams.get("interval") === "1m" && response.status() === 200;
      } catch (_) { return false; }
    });
    await page.locator("#interval").selectOption("1m");
    const oneMinuteResponse = await oneMinuteResponsePromise;
    const oneMinutePayload = await oneMinuteResponse.json();
    candlePayloads["1m"] = oneMinutePayload;
    assert.equal(oneMinutePayload.interval, "1m");
    await page.waitForFunction(
      count => document.querySelector("#count")?.textContent === String(count) &&
        document.querySelector("#message")?.textContent?.startsWith("VALIDATED"),
      oneMinutePayload.candles.length,
      { timeout: 15000 }
    );
    candlePayload = oneMinutePayload;
    assert.ok(candlePayloads["1m"], "1m API batch was not retained");
    const oneMinuteUi = await page.evaluate(() => ({
      price: document.querySelector("#price").textContent,
      stamp: document.querySelector("#stamp").textContent,
      volume: document.querySelector("#volume").textContent,
      count: document.querySelector("#count").textContent,
      message: document.querySelector("#message").textContent,
      canvas: (() => {
        const c = document.querySelector("#chart canvas");
        const r = c.getBoundingClientRect();
        return { width: r.width, height: r.height };
      })(),
      bars: typeof bars !== "undefined" ? bars.map(b => ({
        open_time: b.open_time, open: Number(b.open), high: Number(b.high), low: Number(b.low),
        close: Number(b.close), volume: String(b.volume)
      })) : null,
      emaOverlayData: typeof emaOverlayData !== "undefined" ? emaOverlayData : null,
      vwapOverlayData: typeof vwapOverlayData !== "undefined" ? vwapOverlayData : null,
      chartIndicatorStatus: document.querySelector("#chartIndicatorStatus")?.textContent || ""
    }));
    const oneMinuteLast = oneMinutePayload.candles[oneMinutePayload.candles.length - 1];
    assert.equal(Number(oneMinuteUi.price.replaceAll(",", "")), Number(oneMinuteLast.close));
    assert.equal(oneMinuteUi.volume, oneMinuteLast.volume);
    assert.equal(oneMinuteUi.count, String(oneMinutePayload.candles.length));
    assert.ok(oneMinuteUi.canvas.width > 100 && oneMinuteUi.canvas.height > 100);
    assert.ok(oneMinuteUi.bars, "browser could not inspect the 1m chart batch");
    assert.equal(oneMinuteUi.chartIndicatorStatus.startsWith("READY"), true, "1m indicator overlays did not reach READY");
    assert.deepEqual(oneMinuteUi.emaOverlayData, oneMinutePayload.indicators.ema_series);
    assert.deepEqual(oneMinuteUi.vwapOverlayData, oneMinutePayload.indicators.vwap_series);
    assert.equal(oneMinuteUi.bars.length, oneMinutePayload.candles.length);
    for (let i = 0; i < oneMinutePayload.candles.length; i++) {
      const source = oneMinutePayload.candles[i];
      const chart = oneMinuteUi.bars[i];
      assert.equal(chart.open_time, source.open_time, `1m chart open_time differs at candle ${i}`);
      for (const field of ["open", "high", "low", "close"]) {
        assert.equal(chart[field], Number(source[field]), `1m chart ${field} differs at candle ${i}`);
      }
      assert.equal(chart.volume, source.volume, `1m chart volume differs at candle ${i}`);
    }
    const oneMinutePixels = await page.evaluate(() => {
      const canvases = [...document.querySelectorAll("#chart canvas")];
      let green = 0;
      let red = 0;
      let ema = 0;
      let vwap = 0;
      let sampled = 0;
      for (const canvas of canvases) {
        const ctx = canvas.getContext("2d", { willReadFrequently: true });
        if (!ctx || canvas.width === 0 || canvas.height === 0) continue;
        const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
        for (let p = 0; p < pixels.length; p += 16) {
          const r = pixels[p], g = pixels[p + 1], b = pixels[p + 2], alpha = pixels[p + 3];
          if (alpha < 160) continue;
          sampled++;
          if (Math.abs(r - 54) < 35 && Math.abs(g - 201) < 45 && Math.abs(b - 143) < 45) green++;
          if (Math.abs(r - 241) < 35 && Math.abs(g - 107) < 45 && Math.abs(b - 117) < 45) red++;
          if (Math.abs(r - 242) < 30 && Math.abs(g - 191) < 30 && Math.abs(b - 88) < 30) ema++;
          if (Math.abs(r - 86) < 30 && Math.abs(g - 199) < 30 && Math.abs(b - 215) < 30) vwap++;
        }
      }
      return { canvas_count: canvases.length, sampled_pixels: sampled, green_candle_color_pixels: green, red_candle_color_pixels: red, ema_overlay_color_pixels: ema, vwap_overlay_color_pixels: vwap };
    });
    const oneMinuteVisiblePixels = oneMinutePixels.green_candle_color_pixels + oneMinutePixels.red_candle_color_pixels;
    assert.ok(oneMinutePixels.canvas_count > 0 && oneMinuteVisiblePixels >= 8,
      "1m candlesticks are not visibly rendered: " + JSON.stringify(oneMinutePixels));
    assert.ok(oneMinutePixels.ema_overlay_color_pixels >= 3 && oneMinutePixels.vwap_overlay_color_pixels >= 3,
      "1m EMA/VWAP overlays are not visibly rendered: " + JSON.stringify(oneMinutePixels));
    const expectedOneMinuteStamp = new Date(oneMinuteLast.close_time).toISOString().replace("T", " ").replace(".000Z", " UTC");
    assert.equal(oneMinuteUi.stamp, expectedOneMinuteStamp, "1m displayed UTC time differs from source batch");
    const oneMinuteResponsiveViewports = [];
    for (const viewport of [{ width: 390, height: 844 }, { width: 768, height: 1024 }, { width: 1440, height: 1000 }]) {
      await page.setViewportSize(viewport);
      const minimumChartPlotWidth = viewport.width <= 600 ? 200 : viewport.width <= 800 ? 400 : 900;
      try {
        await page.waitForFunction((minimum) => {
          const container = document.querySelector("#chart");
          const canvas = document.querySelector("#chart canvas");
          const rect = canvas?.getBoundingClientRect();
          return !!rect && rect.width > minimum && rect.width <= container.clientWidth + 1 &&
            document.documentElement.scrollWidth <= window.innerWidth + 1;
        }, minimumChartPlotWidth, { timeout: 10000 });
      } catch (error) {
        const diagnostics = await page.evaluate(() => {
          const container = document.querySelector("#chart");
          const canvas = document.querySelector("#chart canvas");
          const rect = canvas?.getBoundingClientRect();
          return {
            viewportWidth: window.innerWidth,
            documentWidth: document.documentElement.scrollWidth,
            bodyWidth: document.body.scrollWidth,
            chartContainerWidth: container?.clientWidth || 0,
            canvasWidth: rect?.width || 0,
            appShellWidth: document.querySelector(".app-shell")?.getBoundingClientRect().width || 0,
            pageHostWidth: document.querySelector(".page-host")?.getBoundingClientRect().width || 0
          };
        });
        throw new Error("responsive chart wait failed: " + JSON.stringify(diagnostics) + "; " + error.message);
      }
      const layout = await page.evaluate(() => {
        const container = document.querySelector("#chart");
        const canvas = document.querySelector("#chart canvas");
        const rect = canvas?.getBoundingClientRect();
        return {
          viewportWidth: window.innerWidth,
          documentWidth: document.documentElement.scrollWidth,
          containerWidth: container.clientWidth,
          chartWidth: rect ? rect.width : 0,
          chartHeight: rect ? rect.height : 0,
          horizontalOverflow: document.documentElement.scrollWidth > window.innerWidth + 1
        };
      });
      assert.ok(layout.chartWidth > minimumChartPlotWidth && layout.chartHeight > 200, "1m chart is not usable at viewport " + viewport.width + ": " + JSON.stringify(layout));
      assert.ok(layout.chartWidth <= layout.containerWidth + 1, "1m chart canvas did not resize to its container at viewport " + viewport.width + ": " + JSON.stringify(layout));
      assert.equal(layout.horizontalOverflow, false, "1m chart horizontal overflow at viewport " + viewport.width + ": " + JSON.stringify(layout));
      oneMinuteResponsiveViewports.push(layout);
    }
    await page.setViewportSize({ width: 1440, height: 1000 });

    await page.screenshot({ path: "artifacts/native-ohlcv-dashboard-browser-smoke.png", fullPage: true });
    const evidence = {
      schema_version: 1,
      status: "PASS",
      source: candlePayload.source,
      source_reader: candlePayload.source_reader,
      source_symbol: candlePayload.source_symbol,
      symbol_mapping_verified: candlePayload.symbol_mapping_verified,
      execution_instrument_mapping_verified: candlePayload.execution_instrument_mapping_verified,
      volume_semantics_contract: candlePayload.volume_semantics_contract,
      trade_count_available: candlePayload.trade_count_available,
      taker_buy_flow_available: candlePayload.taker_buy_flow_available,
      venue: candlePayload.venue,
      product: candlePayload.product,
      symbol: candlePayload.symbol,
      interval: candlePayload.interval,
      intervals_verified: {
        "15m": { candle_count: fifteenMinutePayload.candles.length, input_batch_sha256: fifteenMinutePayload.input_batch_sha256 },
        "1m": { candle_count: oneMinutePayload.candles.length, input_batch_sha256: oneMinutePayload.input_batch_sha256 }
      },
      input_batch_sha256: candlePayload.input_batch_sha256,
      strategy_v2_status_code: strategyV2StatusCode,
      strategy_v2_status: strategyV2Payload.status,
      strategy_v2_decision: strategyV2Payload.decision,
      strategy_v2_source: strategyV2Payload.source || "gateio_public_spot",
      strategy_v2_symbol: strategyV2Payload.symbol || "BTC_USDT",
      strategy_v2_execution_enabled: strategyV2Payload.execution_enabled,
      candle_count: candlePayload.candles.length,
      chart_canvas: oneMinuteUi.canvas,
      responsive_viewports: responsiveViewports,
      one_minute_responsive_viewports: oneMinuteResponsiveViewports,
      visible_candle_pixels: oneMinutePixels,
      external_chart_cdn_requested: externalChartCdnRequested,
      direct_market_data_request_from_browser: directMarketDataRequest,
      displayed_close_matches_source: true,
      displayed_volume_matches_source: true,
      chart_input_batch_matches_api_batch: true,
      chart_all_candles_match_api_batch: true,
      execution_enabled: false,
      logo_asset_response: logoAssetResponse,
      logo_rendered: !!ui.logo && ui.logo.complete && ui.logo.naturalWidth > 0 && ui.logo.naturalHeight > 0,
      message: oneMinuteUi.message
    };
    // A 200 response is not sufficient: a degraded batch must never remain visible as VALIDATED.
    const candleRouteMatcher = url => new URL(url).pathname === "/api/candles";
    await page.waitForFunction(() => !document.querySelector("#refresh")?.disabled, null, { timeout: 10000 });
    await page.route(candleRouteMatcher, async route => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          schema: "hes.market_candles_view.v1",
          status: "gaps_present",
          source: "gateio_public_spot",
          source_reader: "global_market_data_reader_v1",
          venue: "gateio",
          product: "spot",
          symbol: "BTCUSDT",
          source_symbol: "BTC_USDT",
          symbol_mapping_verified: true,
          input_batch_sha256: "a".repeat(64),
          execution_enabled: false,
          orders_placed: false,
          gaps: [{ expected_open_time_ms: 1, next_observed_open_time_ms: 120001, missing_intervals: 1 }],
          candles: [{ open_time: 1, close_time: new Date().toISOString(), open: "1", high: "2", low: "1", close: "2", volume: "1" }],
          feature_ready: true,
          latest_age_seconds: 1,
          stream_status: "disabled",
          stream_reason: "test_fixture"
        })
      });
    });
    await page.locator("#refresh").click();
    await page.waitForFunction(() => {
      const message = document.querySelector("#message")?.textContent || "";
      return message.startsWith("FAIL CLOSED") &&
        document.querySelector("#price")?.textContent === "—" &&
        document.querySelector("#stamp")?.textContent === "—" &&
        document.querySelector("#volume")?.textContent === "—" &&
        document.querySelector("#count")?.textContent === "—";
    }, null, { timeout: 10000 });
    const gapStateUi = await page.evaluate(() => ({
      message: document.querySelector("#message")?.textContent || "",
      price: document.querySelector("#price")?.textContent || "",
      stamp: document.querySelector("#stamp")?.textContent || "",
      volume: document.querySelector("#volume")?.textContent || "",
      count: document.querySelector("#count")?.textContent || "",
      chartIndicatorStatus: document.querySelector("#chartIndicatorStatus")?.textContent || "",
      emaOverlayData: typeof emaOverlayData !== "undefined" ? emaOverlayData : null,
      vwapOverlayData: typeof vwapOverlayData !== "undefined" ? vwapOverlayData : null
    }));
    assert.ok(gapStateUi.message.includes("Persisted candle gaps detected"), "gapped API payload was not explicitly rejected");
    assert.deepEqual([gapStateUi.price, gapStateUi.stamp, gapStateUi.volume, gapStateUi.count], ["—", "—", "—", "—"]);
    assert.equal(gapStateUi.emaOverlayData.length, 0);
    assert.equal(gapStateUi.vwapOverlayData.length, 0);
    assert.ok(gapStateUi.chartIndicatorStatus.startsWith("GATED"));
    await page.unroute(candleRouteMatcher);

    // Even a structurally valid HTTP 200 batch is rejected when its selected timeframe is stale.
    const staleRouteMatcher = url => new URL(url).pathname === "/api/candles";
    await page.waitForFunction(() => !document.querySelector("#refresh")?.disabled, null, { timeout: 10000 });
    await page.route(staleRouteMatcher, async route => {
      const requestUrl = new URL(route.request().url());
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          schema: "hes.market_candles_view.v1",
          status: "ok",
          source: "gateio_public_spot",
          source_reader: "global_market_data_reader_v1",
          venue: "gateio",
          product: "spot",
          symbol: "BTCUSDT",
          source_symbol: "BTC_USDT",
          symbol_mapping_verified: true,
          input_batch_sha256: "a".repeat(64),
          interval: requestUrl.searchParams.get("interval"),
          latest_age_seconds: 5000,
          execution_enabled: false,
          orders_placed: false,
          gaps: [],
          candles: [{ open_time: 1, close_time: new Date().toISOString(), open: "1", high: "2", low: "1", close: "2", volume: "1" }],
          feature_ready: true,
          stream_status: "disabled",
          stream_reason: "test_fixture"
        })
      });
    });
    await page.locator("#interval").selectOption("1h");
    await page.waitForFunction(() => {
      const message = document.querySelector("#message")?.textContent || "";
      return message.startsWith("FAIL CLOSED") && message.includes("Stale candle batch") &&
        document.querySelector("#price")?.textContent === "—" &&
        document.querySelector("#stamp")?.textContent === "—" &&
        document.querySelector("#volume")?.textContent === "—" &&
        document.querySelector("#count")?.textContent === "—";
    }, null, { timeout: 10000 });
    const staleTimeframeUi = await page.evaluate(() => ({
      message: document.querySelector("#message")?.textContent || "",
      price: document.querySelector("#price")?.textContent || "",
      stamp: document.querySelector("#stamp")?.textContent || "",
      volume: document.querySelector("#volume")?.textContent || "",
      count: document.querySelector("#count")?.textContent || "",
      chartIndicatorStatus: document.querySelector("#chartIndicatorStatus")?.textContent || "",
      emaOverlayData: typeof emaOverlayData !== "undefined" ? emaOverlayData : null,
      vwapOverlayData: typeof vwapOverlayData !== "undefined" ? vwapOverlayData : null
    }));
    assert.deepEqual([staleTimeframeUi.price, staleTimeframeUi.stamp, staleTimeframeUi.volume, staleTimeframeUi.count], ["—", "—", "—", "—"]);
    assert.equal(staleTimeframeUi.emaOverlayData.length, 0);
    assert.equal(staleTimeframeUi.vwapOverlayData.length, 0);
    assert.ok(staleTimeframeUi.chartIndicatorStatus.startsWith("GATED"));
    await page.unroute(staleRouteMatcher);
    evidence.stale_timeframe_fail_closed = true;
    evidence.stale_timeframe_ui = staleTimeframeUi;
    require("node:fs").writeFileSync(
      "artifacts/native-ohlcv-dashboard-gap-state-smoke.json",
      JSON.stringify({
        schema_version: 1,
        status: "PASS",
        simulated_http_status: 200,
        simulated_api_status: "gaps_present",
        ui_status: "FAIL_CLOSED",
        stale_chart_values_cleared: true,
        execution_enabled: false
      }, null, 2) + "\n"
    );
    evidence.gap_state_fail_closed = true;
    evidence.gap_state_ui = gapStateUi;
    // Exercise the actual authenticated Mother Command Center in Chromium.
    const chatToken = process.env.HES_MOTHER_CHAT_TOKEN;
    assert.ok(typeof chatToken === "string" && chatToken.length >= 32, "ephemeral browser-test chat token is missing");
    assert.equal(await page.locator("#motherChatPanel").count(), 1, "Mother Command Center panel is missing");
    await page.locator('.section-nav a[data-page="ai"]').click();
    await page.waitForFunction(() => {
      const panel = document.querySelector("#motherChatPanel");
      return panel && !panel.hidden;
    });
    assert.ok(await page.locator('.section-nav a[data-page="ai"]').evaluate(el => el.classList.contains("is-active")),
      "HES AI page navigation did not activate its page");
    await page.locator("#motherChatToken").fill(chatToken);
    const loginResponsePromise = page.waitForResponse(response => {
      try { return new URL(response.url()).pathname === "/api/mother-chat/session"; } catch (_) { return false; }
    });
    await page.locator("#motherChatUnlock").click();
    const loginResponse = await loginResponsePromise;
    const loginPayload = await loginResponse.json();
    assert.equal(loginResponse.status(), 200, "Mother Command Center login failed: " + JSON.stringify(loginPayload));
    await page.waitForFunction(() => document.querySelector("#motherChatWorkspace") && !document.querySelector("#motherChatWorkspace").hidden);
    assert.equal(await page.locator("#motherChatToken").inputValue(), "", "access token must be cleared from the form after login");

    await page.locator("#motherChatInput").fill("tell me a joke");
    const chatResponsePromise = page.waitForResponse(response => {
      try { return new URL(response.url()).pathname === "/api/mother-chat"; } catch (_) { return false; }
    });
    await page.locator("#motherChatSend").click();
    const chatResponse = await chatResponsePromise;
    assert.equal(chatResponse.status(), 200, "Mother chat message endpoint did not respond");
    const chatPayload = await chatResponse.json();
    assert.equal(chatPayload.status, "NEEDS_CLARIFICATION", "unsupported input must request clarification");
    assert.equal(chatPayload.external_llm_used, false, "free Command Center must not call an external LLM");
    assert.equal(chatPayload.execution_enabled, false);
    assert.equal(chatPayload.orders_placed, false);
    await page.waitForFunction(() => [...document.querySelectorAll(".mother-chat-message")].some(
      node => node.textContent.includes("Please specify one supported task")
    ));
    await page.locator("#motherChatLogout").click();
    await page.waitForFunction(() => document.querySelector("#motherChatLogin") && !document.querySelector("#motherChatLogin").hidden);
    evidence.mother_chat_ui = {
      panel_present: true,
      login_http_status: loginResponse.status(),
      message_http_status: chatResponse.status(),
      unsupported_intent_status: chatPayload.status,
      external_llm_used: chatPayload.external_llm_used,
      execution_enabled: chatPayload.execution_enabled,
      orders_placed: chatPayload.orders_placed,
      logout_locked_ui: true
    };
    await page.setViewportSize({ width: 390, height: 844 });
    const chatMobileLayout = await page.evaluate(() => ({
      viewport_width: window.innerWidth,
      document_width: document.documentElement.scrollWidth,
      panel_width: document.querySelector("#motherChatPanel")?.getBoundingClientRect().width || 0
    }));
    assert.ok(chatMobileLayout.panel_width > 300 && chatMobileLayout.panel_width <= 391,
      "Mother Command Center panel is not responsive on mobile: " + JSON.stringify(chatMobileLayout));
    assert.ok(chatMobileLayout.document_width <= chatMobileLayout.viewport_width + 1,
      "Mother Command Center causes horizontal page overflow on mobile: " + JSON.stringify(chatMobileLayout));
    await page.screenshot({ path: "artifacts/mother-chat-command-center-browser-smoke.png", fullPage: true });
    evidence.mother_chat_ui.mobile_layout = chatMobileLayout;
    require("node:fs").writeFileSync("artifacts/native-ohlcv-dashboard-browser-smoke.json", JSON.stringify(evidence, null, 2) + "\n");
    process.stdout.write(JSON.stringify({ ...evidence, gap_state_fail_closed: true, gap_state_ui: gapStateUi }) + "\n");
  } finally {
    await browser.close();
  }
})().catch(error => {
  process.stderr.write(String(error.stack || error) + "\n");
  process.exit(1);
});

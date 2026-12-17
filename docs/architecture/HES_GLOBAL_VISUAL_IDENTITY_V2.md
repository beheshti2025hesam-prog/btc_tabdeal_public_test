# HES Global Visual Identity v2

**Status:** implementation candidate — presentation-only, forward-only  
**Parent baseline:** `hes-dashboard-forward-20261213-visual-first-v1`  
**Parent source:** `b88f29ee508f64307175fd642fd57ced3363d99d`

## Product direction

**Complex intelligence. Simple experience.** HES uses concise, decision-oriented headings; a consistent icon language; chart-first analysis; and progressive disclosure for deep diagnostics. Visual simplification must never hide uncertainty, evidence, data quality, NO TRADE or Risk Gate vetoes.

## Design language

- **Palette:** Obsidian surfaces, Arctic text, restrained Teal primary accent, blue secondary accent, and semantic green/amber/red only for real states.
- **Typography:** system-first sans-serif stack with Persian-capable fallbacks; tabular numerals for market and performance values.
- **Icons:** self-contained SVG line icons applied through CSS masks. No external icon font, runtime, paid library or network dependency.
- **Surfaces:** consistent card radius, border, spacing, focus treatment and responsive metric tiles.
- **Charts:** retain the existing pinned Lightweight Charts renderer and verified Gate.io data path. Add no parallel chart engine.

## Navigation and information architecture

Expose all existing 11 dashboard sections in the primary horizontal navigation: Market, Entry, Indicators, Strategy, Opportunity, Mother, Command Center, News, Safety, Documentation and Journal. This makes existing sections discoverable; it does not remove or rename their underlying capabilities.

## Mandatory implementation rules

1. Shared visual tokens/components are the single source of truth.
2. Progressive disclosure keeps summaries concise while preserving full diagnostics and evidence.
3. Mobile, tablet and desktop share one responsive system; Persian RTL and LTR must both work.
4. Decision-first hierarchy keeps system health, data quality, market state, NO TRADE and risk vetoes explicit.
5. Accessibility requires semantic labels, sufficient contrast, visible focus, reduced-motion support and text/table equivalents for charts.

## Scope boundary

This layer changes presentation only. It must not change market-data source, candle calculations, indicators, strategy routing, decision authority, risk policy, journal semantics, authentication, news processing, execution permissions or order routes. No dashboard section, data field, chart control or current capability may be deleted.

## Acceptance

- All 11 existing panels remain present and reachable.
- Existing browser and backend tests remain green.
- Chromium visual checks cover desktop and mobile, RTL and LTR, no horizontal overflow, icon rendering and navigation discoverability.
- Data/decision behavior and read-only safety controls remain unchanged.
- The protected live baseline is never edited in place. A candidate must pass exact-head CI, independent review, screenshot comparison and the protected forward-release guard before any controlled deployment.


## Chart-led analytics — first slice

- Opportunity panel charts are generated only from the verified /api/opportunity-performance projection after its schema, source, read-only and no-execution contract passes.
- First slice: absolute opportunity-stage counts, strategy-family candidate/outcome counts, and aggregated reason-code counts by stage.
- Stage counts are explicitly labeled as absolute counts, not a nested conversion funnel; family candidate/outcome counts use the API's canonical fields and are not converted into win rates; aggregated reason-code counts are not represented as first-failure attribution or independent gate failures.
- Existing evidence tables remain the accessible textual equivalent. Charts are blocked and cleared when the API is stale, unavailable, or fails validation.
- No time-series chart is fabricated from snapshots. Time-series performance charts require a verified timestamped OOS/outcome series with cohort identity, source hash, and comparable observation windows.
- These visualizations are descriptive only and have no strategy, Risk Gate, decision, paper authorization, or execution authority.

## Chart selection catalog

Choose chart form by the data shape and the decision question. The following chart types are supported design options; this is not a requirement to use all of them on every screen.

| Chart type | Appropriate use |
|---|---|
| Column | Compare a small number of discrete stages or categories. |
| Bar | Rank categories or reason codes, especially with longer labels. |
| Pie | Show a small set of mutually exclusive parts of a verified whole. |
| Doughnut | Show composition when a compact center label adds useful context; the parts must still sum to a verified whole. |
| Line | Show a genuinely timestamped chronological series, such as verified price or performance observations. |
| Area | Show magnitude or cumulative change over time when the area encoding is meaningful and not misleading. |
| Scatter | Examine relationships between two numeric variables; do not imply causation. |
| Radar / spider | Compare a small number of entities across normalized, comparable dimensions with clearly disclosed scales. |
| Gauge | Show one bounded metric against explicit, meaningful thresholds; never use an arbitrary decorative score. |
| Comparison | Compare strategy families or variants only with canonical, comparable fields and disclosed sample sizes/cohorts. |

### Chart integrity rules

- Use the existing pinned Lightweight Charts renderer for its established candle/time-series role. Do not add a parallel chart engine or external CDN as part of this visual layer.
- Other chart forms must remain lightweight, self-contained and accessible, with a text/table equivalent.
- A chart must disclose its source, scope, units, sample size and freshness where relevant.
- Absolute stage counts are not a nested conversion funnel. Raw candidate/outcome counts are not win rates. Aggregated reason-code counts are not first-failure attribution. Do not relabel or visually imply otherwise.
- Time-series charts require verified timestamps, cohort identity and provenance. Never manufacture a timeline from snapshots or aggregate totals.
- Stale, unavailable, mismatched or invalid evidence blocks and clears the chart; do not preserve a stale visual as if it were current.
- Charts are descriptive unless a separately approved contract says otherwise. They never gain strategy, Risk Gate, decision, paper authorization or execution authority.

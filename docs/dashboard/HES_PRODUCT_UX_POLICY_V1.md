# HES Trade Agent — Minimalist Product UX & Navigation Policy

**Accepted:** 2026-12-20  
**Priority:** P1 — early product workstream, after active P0 evidence/capital-protection/security blockers  
**Status:** Accepted requirement; implementation and release acceptance remain open.

## Product direction

Use the clarity, low information density and fast discoverability associated with leading global analytics products (including CoinGlass) as a benchmark, without copying another product's brand. HES should feel simple on the surface while retaining full analytical depth and safety evidence underneath.

## Five binding pillars

1. **Title-led:** concise, meaningful headings replace long explanatory prose on primary screens. Explanations remain available on demand.
2. **Icon-led:** one beautiful, consistent, semantic icon family. Use labels/tooltips where ambiguity or accessibility requires them; never rely on icons alone for safety-critical actions.
3. **Chart-led:** choose charts by the question and data semantics: Column, Bar, Pie, Doughnut, Line, Area, Scatter, Radar/Spider, Gauge and Comparison. Do not force a chart where a compact metric/table is clearer. Every chart needs meaningful labels, units, scale, time window and source context, plus an accessible equivalent.
4. **Menu-led, not scroll-led:** primary navigation and shallow grouped menus/tabs expose all major capabilities directly. Users must not need to scroll through a long landing page to find a section. Scrolling is acceptable within the selected section's content, tables, charts and detail views.
5. **Simple, intuitive UX:** calm, uncluttered screens; clear hierarchy; predictable interactions; progressive disclosure; minimal cognitive load; no redundant controls, dense prose or confusing nested navigation.

## Information architecture

Organize the existing product capabilities into clear destinations such as Command Center, Market, Strategies, Agents, Risk, Journal, Research and Settings. This is a navigation grouping guide, not authorization to rename or remove existing routes. Final labels and grouping must be based on an inventory of the real deployed dashboard.

## Non-negotiable preservation rules

- Preserve every existing dashboard section, route, agent, strategy, chart/data capability, journal, evidence trail, backend contract and permission boundary.
- Simplify presentation, not intelligence or capability. Advanced diagnostics move behind discoverable detail views; they are not deleted.
- Keep Mother decisions, NO_TRADE, Risk Gate vetoes, stale/invalid data, source freshness and uncertainty explicit and prominent. Never hide safety-critical states in a submenu.
- Preserve the approved HES logo, brand identity and locked visual baseline. No arbitrary redesign or regression.
- Reuse the current frontend, shared Design System, icons and charting before introducing new dependencies or parallel implementations.
- Support mobile, tablet and desktop, Persian RTL and LTR. Use compact/drawer navigation on narrow screens where appropriate.
- No changes to trading logic, strategy thresholds, journal semantics, risk policy, execution authority, services or production state are implied by this UX policy.

## Priority and execution

**P1 — schedule early**, immediately after protecting active P0 trading-evidence, capital-protection and security blockers.

1. UX0: inventory the deployed dashboard, exact source revision, all current routes/panels, navigation, scroll behavior, design tokens and chart components.
2. UX1: design a shallow menu-led information architecture that exposes all existing capabilities without losing routes.
3. UX2: apply concise headings, semantic icons, appropriate charts and progressive disclosure using existing shared components.
4. UX3: test all sections, mobile/tablet/desktop, RTL/LTR, accessibility, overflow, chart empty/error/stale states and decision/risk visibility.
5. UX4: run exact-head browser visual checks and full regression; compare screenshots with the approved HES baseline; review and release only through the existing controlled release/rollback process.

## Acceptance gate

- Every major capability is reachable from primary navigation.
- Core destinations are discoverable without long page-wide scrolling.
- Primary screens communicate system/market/decision/risk/data-quality state at a glance.
- Advanced evidence and diagnostics remain available through clear drill-down paths.
- No existing capability or safety state is removed, hidden or weakened.
- Responsive, RTL/LTR, accessibility, browser visual regression and full repository tests pass on the exact candidate.
- Independent review and controlled-release evidence are recorded before the work is marked complete.

**Carry-forward:** include this policy in Project DNA, Roadmap, dashboard/application documentation and every Master Checkpoint until implementation passes acceptance.

# HES Dashboard Visual-First Acceptance — 2026-12-13

## Scope
- Presentation-only icon-first and number-first visual hierarchy.
- New stylesheet `web/static/dashboard-visual-first.css`; no strategy, market-data, risk, decision, journal, or execution logic changes.
- Market figures use direction-safe numeric rendering and do not wrap on mobile.
- Existing evidence, safety panels, and progressive disclosure remain available.

## Verification
- Full repository regression: 1,922 passed; 106 subtests passed.
- Python compileall: PASS.
- Chromium 141 / Playwright 1.56.1: desktop 1440x1000 and mobile 390x844 PASS.
- Persian RTL and English LTR, timeframe and symbol switching, 39 indicator rows, fail-closed behavior, no horizontal page overflow, and zero fixture browser errors verified.
- Live dashboard was opened read-only in Chromium; candidate CSS was overlaid in the browser response only. No production file, pointer, or service was changed during visual review.

## Protected-baseline deployment verification — 2026-12-13

The earlier "candidate remains staged" note above describes the review state before deployment and is superseded by this post-deployment verification.

- Active immutable VPS release: `/opt/hes-trade-agent/releases/hes-dashboard-forward-20261213-visual-first-v1`.
- Active pointer: `/opt/hes-trade-agent/dashboard-current` → the release above.
- Dashboard service: `hes-readonly-dashboard.service` active; exactly one dashboard process observed.
- Recorded source/base commit in the release manifest: `b88f29ee508f64307175fd642fd57ced3363d99d` (GitHub signature verified). This is provenance metadata; the active dashboard-only bundle is independently identified by its 885-entry VPS release manifest and is not assumed byte-for-byte identical to the GitHub tree at that commit.
- Release manifest: 885 entries; manifest SHA-256 `3ddb06a9b55443a86af83120cad9fe80031e4926a60db34ecc4857efcd7e2160`.
- VPS verification: all 885/885 manifest-listed files checked; zero missing files and zero hash mismatches.
- Protected visual asset hashes:
  - `web/static/dashboard-visual-first.css`: `c814ca45a2a46c71308b8edfe0244c7ec9b3fb1c5e3563b0c6d2cc3a91007db2`
  - `web/static/dashboard.css`: `4d88abfb1ec1e6fbaea21ab7010178552568dab8fb27af2f75b016f1b40e442c`
  - `web/static/dashboard.js`: `a36acdf238136f891a49ba45120d46f297448730989f61b0217cf97e18347afa`
  - `web/dashboard.py`: `90924b4cb521499baadb3afb0115556bf4e1a9758686d31fa817533fb765e298`
  - `web/static/hes-mark.svg`: `1d6ae7d7ecdbe063f0fb143666ca6481cdcc7086eea37f3a79f7aa98742e5371`
  - `web/static/hes-official-emblem.png`: `b4210c96088bee766b64163d6c64c78f3a9d96843dc63b952b94def0ba8b7484`
  - `web/static/hes-official-logo.png`: `60fb1040d8877b25a67fde3f463edc62e685b20bb6c49fc44f96589e14a2fff0`
- The currently visible header logo is `hes-official-emblem.png`; the favicon is `hes-official-logo.png`. The retained `hes-mark.svg` is also hash-locked but is not the visible logo in this dashboard-only bundle.
- The active bundle's dashboard Python, base CSS, and JavaScript hashes differ from the GitHub source tree at the recorded base commit; do not rebuild or replace this protected bundle from the general application source as part of an unrelated deployment.
- Runtime smoke: `/healthz`, `/`, `/static/dashboard.css`, and `/static/dashboard-visual-first.css` returned HTTP 200 with the expected security headers.
- Health contract observed: `mode=NO_TRADE_ONLY`, `execution_enabled=false`, `orders_placed=false`, source `gateio_public_spot`, reader `global_market_data_reader_v1`.
- Parent release `hes-dashboard-forward-20261213-journal-opportunity-separation-v1` remains present for rollback.

## Protected visual baseline policy

- Treat the active release and all manifest-verified hashes above as the current visual baseline. Do not overwrite or revert them as part of unrelated backend work. The release manifest, not the recorded base commit alone, is the authoritative content identity for this VPS-derived dashboard bundle.
- PRs #609 and #611 are not authorized to change dashboard HTML, CSS, JS, logo assets, static routing, or dashboard release pointers.
- Any future visual change requires a separate exact-head browser acceptance on desktop 1440×1000 and mobile 390×844, Persian RTL and English LTR, responsive/no-overflow checks, and explicit release approval.
- A failed visual acceptance blocks release. Rollback must use the retained immutable parent release and change only the dashboard pointer/service; never use `git reset`, `git clean`, or overwrite the sole VPS working tree.
- The release is presentation-only. Strategy, market-data, risk, decision, journal, execution and order logic remain unchanged.
- Execution remains disabled; `NO_TRADE_ONLY` is unchanged.

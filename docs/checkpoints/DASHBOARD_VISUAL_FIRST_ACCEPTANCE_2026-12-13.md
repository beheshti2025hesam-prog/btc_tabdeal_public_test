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

## Release boundary
- Candidate remains forward-only and staged.
- Production pointer and service remain unchanged pending the protected-baseline release gate.
- Execution remains disabled; NO_TRADE_ONLY is unchanged.

# SDE-06A Intraday Activity and Realized-Volatility Seasonality Audit V1

## Status and purpose

This is a preregistered, descriptive market-structure audit, not a trading strategy and not a strategy-performance test. It does not consume one of the 30 confirmatory SDE strategy-hypothesis slots. Its sole purpose is to test whether a stable time-of-day or day-of-week activity/volatility pattern exists in the exact BTC_USDT futures proxy data before anyone proposes a time filter.

No directional returns, signal outcomes, trade journals, strategy parameters, or win rates are examined. No best-performing hour is selected after looking at the profile.

## Frozen data

- Venue/instrument: Gate.io BTC_USDT USDT perpetual.
- Timeframe: 5-minute OHLCV.
- Period: 2023-01-01 through 2024-12-31 UTC only.
- Normalized data manifest SHA-256: bcc0c2d76f83a6060337b07bdcec40d4be290cadea6d1342880e5a81c428542a.
- Primary file: futures_5m.csv, whose SHA-256 and row boundaries are bound by the normalized manifest.
- The runner must refuse any row outside the frozen period and must not read 2025–2026 historical data.
- The raw data is the exchange-reported futures volume field; its unit is preserved as supplied, and volume shares are normalized within complete UTC days/weeks. No assumption is made that the field is base-asset or quote-asset turnover.

## Predeclared metrics

For each 5-minute bar:

1. Contract-volume activity: raw volume.
2. Realized-variance contribution: squared close-to-close 5-minute log return, only when the previous bar is exactly 5 minutes earlier.
3. High-low range proxy: (high-low)/close. This is a price-range proxy, not bid-ask spread, order-book depth, or measured liquidity.

For each complete UTC day (exactly 288 valid 5-minute bars and 12 bars in every hour), compute the 24 hourly shares of daily volume and daily realized variance. Incomplete days are excluded from primary daily analysis.

For each complete UTC week (7 complete UTC days), compute the 168 hourly shares of weekly volume and weekly realized variance. Incomplete weeks are excluded from the hour-of-week profile.

## Primary confirmatory contrasts

The external literature motivates two fixed contrasts; no alternative hour is selected after observing this dataset.

1. **16:00–17:00 UTC vs the other 23 hours**: compare the daily share in this one predeclared hour against the average share of each of the other 23 hours, separately for volume and realized variance.
2. **Weekend vs weekdays**: within each complete UTC week, compare the mean daily volume and realized variance on Saturday/Sunday against Monday–Friday, using log ratios.

This creates exactly four primary tests. Use week-level effects as the independent blocks. Estimate 95% confidence intervals by 5,000 week-block bootstrap resamples (seed 20261221). Compute two-sided sign-flip permutation p-values with 20,000 draws (seed 20261222) and apply Holm correction across the four primary tests at family-wise alpha 0.05.

## Stability checks and exploratory profiles

- Report each primary effect separately for 2023 and 2024; require at least 12 complete week blocks in each year and matching effect direction in both years to call the pattern stable.
- Report descriptive 24-hour and 168-hour profiles for volume share and realized-variance share. These profiles are exploratory only; no per-bin significance search or best-hour selection is permitted.
- Report the high-low-range-per-volume ratio only as an unvalidated descriptive proxy. It must not be called liquidity or market impact.
- Report the number of complete/incomplete days and weeks and all excluded observations.

## Decision rule

ROBUST_ACTIVITY_OR_VOLATILITY_SEASONALITY_SUPPORTED only if at least one of the four primary tests has a Holm-adjusted p-value below 0.05, its week-block 95% interval excludes zero, and its effect direction agrees in 2023 and 2024.

Otherwise report NO_ROBUST_SEASONALITY_EVIDENCE.

Even a supported result does not authorize a trading rule. It only permits a separate, materially distinct time-filter hypothesis to be written and preregistered before any strategy outcomes are examined.

## Explicit prohibitions

- Do not use directional return signs, SDE-05 trade outcomes, or any strategy-performance results.
- Do not optimize the 16–17 UTC window, scan for a different best hour, or change the test family after seeing results.
- Do not infer true liquidity from OHLCV; this dataset has no historical bid/ask spread or order-book depth.
- Do not use historical 2025–2026 data.
- No Mother/Paper/Risk Gate integration, deployment, account writes, leverage changes, or orders.

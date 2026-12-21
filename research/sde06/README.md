# SDE-06A Research Module

This module contains a descriptive, preregistered audit of UTC intraday activity and realized-variance seasonality. It does not generate trade candidates or evaluate strategy outcomes. It uses only the frozen 2023–2024 Gate.io BTC_USDT perpetual 5m OHLCV file and never reads the SDE-05 trade journals.

The output is limited to complete UTC days/weeks, fixed 16:00–17:00 UTC and weekend/weekday primary contrasts, week-block bootstrap confidence intervals, sign-flip p-values with Holm correction, and descriptive 24/168-bin profiles. OHLCV range-per-volume is explicitly only a proxy, not measured liquidity.

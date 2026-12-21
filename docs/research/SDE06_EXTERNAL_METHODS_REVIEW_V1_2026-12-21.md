# SDE-06 External Methods Review V1 — 2026-12-21

## What established AI signal products publicly describe

### Trade Ideas Holly

Trade Ideas describes Holly as a strategy-search and ranking system, not a conversational chatbot. Its public materials say it maintains a library of strategies, re-tests the library against recent market data, and surfaces ranked signals with entry and stop context. The useful design lesson for HES is the evaluation workflow: a portfolio of independent strategy families, explicit entry/invalidation, repeated evidence checks, and human/risk gates. It is not evidence that Holly's proprietary strategies will work on BTC or on Tabdeal.

Sources:
- https://data.trade-ideas.com/learning-center/ai-in-trading/what-is-holly-ai/
- https://www.trade-ideas.com/features/ai-signals/

### Tickeron Pattern Search Engine

Tickeron publicly describes scanning for geometric chart patterns, distinguishing emerging/confirmed patterns, backtesting detected patterns, and publishing breakout/target/confidence statistics. Its vendor-reported win-rate claims are simulated/product claims, not independently verified evidence for BTC perpetual futures. The useful design lesson is to preserve each pattern occurrence, its exact timestamp, entry/target/expiry, and its own historical outcome denominator; confidence must be calibrated on unseen data, not accepted from a vendor badge.

Sources:
- https://tickeron.com/crypto-pattern-screener/
- https://tickeron.com/trading-investing-101/faq-ai-pattern-search-engine/
- https://tickeron.com/trading-investing-101/tickerons-ai-pattern-engine-delivers-80-win-rate-across-intraday-and-swing-trades/

### TrendSpider AI Strategies

TrendSpider defines its AI Strategy as a fixed risk/reward prediction problem: over a specified future horizon, is price more likely to reach a fixed take-profit than a fixed stop-loss? This maps well to HES's existing triple-barrier outcome journal. The key lesson is to score a probability against a frozen barrier contract, not simply label an indicator state as a signal.

Sources:
- https://help.trendspider.com/kb/ai-strategies/what-is-an-ai-strategy
- https://help.trendspider.com/kb/strategy-tester/what-is-the-strategy-tester/

### QuantConnect research discipline

QuantConnect's research guide explicitly warns that repeatedly selecting the best factors on one dataset produces in-sample winners that often underperform on unseen data. It recommends walk-forward testing, live paper evidence, and testing generalization across conditions. This reinforces HES's preregistration, frozen holdout, and no-post-hoc-tuning rules.

Source:
- https://www.quantconnect.com/docs/v2/writing-algorithms/key-concepts/research-guide

## Academic evidence relevant to time-of-day activity

The literature supports testing activity and volatility seasonality, but it does not support blindly assuming a profitable directional time-of-day rule:

- Baur et al. (2019), using more than 15 million observations across seven exchanges, report no persistent return patterns across time, but persistent trading-volume differences, including lower weekend activity: https://doi.org/10.1016/j.frl.2019.04.023
- Wang, Liu and Hsu (2020) study hourly volume shares and realized variance. They report higher volume and volatility during European/US daytime hours and higher weekday activity than weekends: https://doi.org/10.1016/j.frl.2019.07.016
- Eross et al. (2019) report that volume rises through the day and falls from around 16:00 UTC, volatility is higher around major market opens, and early-morning liquidity is weaker in their sample: https://doi.org/10.1016/j.ribaf.2019.01.008
- Brauneis, Mestel and Theissen (published online 2024; journal volume 2025) study 1,940 pairs on 38 exchanges and report activity, volatility and illiquidity peaks around 16:00–17:00 UTC: https://doi.org/10.1007/s11156-024-01304-1
- Su, Wang and Yuan (2022) find intraday profiles differ by quote currency: USD/EUR pairs show an inverted-U pattern while JPY pairs show an M-shape: https://doi.org/10.1016/j.ribaf.2022.101625

These results are not universal constants. Exchange, quote currency, contract type, sample period and data construction matter. The SDE-06 audit therefore tests a fixed 16:00–17:00 UTC contrast and weekend/weekday contrasts on Gate.io BTC_USDT perpetual data, without searching for a better hour after seeing the results.

## Community discussion: caution, not evidence

Public trader discussions often mention London/New York overlap and session filters as practical ways to reduce noise, but also warn that fixed time windows can decay or be overfit. Such posts are anecdotal and are not used as performance evidence or to choose extra test windows.

## Extracted principles for HES

1. Keep a library of independent strategy families and rank them only after frozen, comparable evaluation.
2. Every candidate needs a timestamp, entry, invalidation, target/expiry, and reconstructable outcome.
3. Probability claims must be tied to a fixed target-before-stop contract and calibrated on unseen data.
4. Retest and walk forward; never optimize and validate on the same observations.
5. Use market-activity seasonality first as a descriptive diagnostic. Do not mistake higher volume/volatility for directional alpha or true liquidity.
6. Vendor win-rate claims are not portable to BTC/Tabdeal and are not accepted without independent replication.

SDE-06 is therefore a data-only activity/realized-volatility seasonality audit. It does not create a trading signal or authorize strategy deployment.

# MSR-01 Results — Multi-Symbol 4h Trend / 1h Pullback Reclaim

Research only. No strategy promoted. 2025 remains untouched.

- Symbols: 15
- Data: Gate.io official Spot 1h/4h archives, 2023–2024 UTC only.
- Dataset SHA-256: da2aadb650885f91c4fe952cd873e0f6175ec4de2ba1f1f44b5e0c7c30a2c804
- Preregistration SHA-256: 866a1fdf1dd9f80edd2b43695d5d31d2db593fab3668a6f9dad44e5fa33cb213
- Evaluator script SHA-256: 8982513d9d087389b9d78dadd54686db32a0d57444c9a81f173a572bd7dfd0d5

## Pooled results

### DEV_2023

| Cost | N | Net win | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---|
| 20_BPS | 1869 | 0.27554842161583737 | -0.06070227834901026 | 0.9256488102921033 | [-0.23574075822916835, 0.07966961810403132] |
| 32_BPS | 1869 | 0.27447833065810595 | -0.13969231115950154 | 0.8400355730200525 | [-0.32098259407048185, -0.0001439782263784177] |
| 40_BPS | 1869 | 0.27340823970037453 | -0.1923523330331624 | 0.78891455061986 | [-0.3740701819199022, -0.050108074639010014] |
| 50_BPS | 1869 | 0.27287319422150885 | -0.2581773603752385 | 0.7307252593993502 | [-0.4446269461682108, -0.11678084131840066] |

Acceptance gate at 32 bps: {'pooled_positions': 1869, 'symbols_with_at_least_20_positions': 15, 'mean_net_r_positive': False, 'net_pf_above_1': False, 'month_block_ci_lower_positive': False, 'sample_gate_pass': True, 'statistical_screen_pass': False}

### EXPLORATORY_2024

| Cost | N | Net win | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---|
| 20_BPS | 1881 | 0.2727272727272727 | -0.07067914848537397 | 0.9130244557027631 | [-0.27935815983143686, 0.09999001386068002] |
| 32_BPS | 1881 | 0.2727272727272727 | -0.1445073980609092 | 0.8331611544602167 | [-0.35435837108680746, 0.026124070878206174] |
| 40_BPS | 1881 | 0.2716640085061138 | -0.19372623111126602 | 0.7851923795707726 | [-0.40233358789272267, -0.017387613680713707] |
| 50_BPS | 1881 | 0.2716640085061138 | -0.25524977242421204 | 0.7303315743057772 | [-0.47135751012100596, -0.08162589042073458] |

Acceptance gate at 32 bps: {'pooled_positions': 1881, 'symbols_with_at_least_20_positions': 15, 'mean_net_r_positive': False, 'net_pf_above_1': False, 'month_block_ci_lower_positive': False, 'sample_gate_pass': True, 'statistical_screen_pass': False}

## Per-symbol 32 bps results

| Symbol | 2023 N | 2023 Mean net R | 2024 N | 2024 Mean net R |
|---|---:|---:|---:|---:|
| BTC_USDT | 105 | -0.07599078701141133 | 117 | -0.11336592198645667 |
| ETH_USDT | 117 | -0.26830047355380476 | 115 | -0.03687762116005425 |
| BNB_USDT | 104 | -0.1689519104402461 | 146 | -0.27433865076160385 |
| XRP_USDT | 118 | -0.009931536383740974 | 121 | -0.15153488607201634 |
| ADA_USDT | 147 | -0.1581393419500059 | 126 | -0.2211422465774889 |
| DOGE_USDT | 138 | -0.24592156398353285 | 123 | 0.13404046390131424 |
| SOL_USDT | 126 | -0.08772625546377366 | 122 | -0.056804939223724676 |
| DOT_USDT | 122 | 0.05697165612464092 | 136 | 0.05884638679067075 |
| LTC_USDT | 124 | -0.3161789370978619 | 134 | -0.41158340961783335 |
| TRX_USDT | 126 | -0.08196529458494443 | 106 | 0.06436644245950372 |
| ETC_USDT | 122 | -0.21370608190814552 | 123 | -0.15899333285483336 |
| BCH_USDT | 120 | -0.20164044358628636 | 132 | -0.11835100304733605 |
| LINK_USDT | 147 | -0.1306686787978068 | 144 | -0.2957437420101055 |
| AVAX_USDT | 137 | 0.03191104108927194 | 130 | -0.29704064997980384 |
| ATOM_USDT | 116 | -0.23315433278799133 | 106 | -0.19726643916858919 |

## Limitations
- Long-only Spot price research; no short-side inference.
- 2024 is exploratory replication, not pristine out-of-sample validation.
- Cost scenarios are assumptions; actual target-venue fee tier and slippage are unverified.
- Pooled drawdown is a diagnostic sum, not a capital-sized portfolio drawdown.
- The fixed 15-pair basket is not a full survivorship-bias-free market universe; results apply only to this prespecified sample.
- Gate.io Spot candles are a price proxy, not Tabdeal contract/mark-price execution history.

## Safety
- Research-only; no production, Mother, Risk Gate, Journal, execution or order state changed.
- No merge to main, deployment, paper activation or live orders.

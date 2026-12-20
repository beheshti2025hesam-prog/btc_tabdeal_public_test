# MSR-01 Results — Multi-Symbol 4h Trend / 1h Pullback Reclaim

Research only. No strategy promoted. 2025 remains untouched.

- Symbols: 15
- Data: Gate.io official Spot 1h/4h archives, 2023–2024 UTC only.
- Dataset SHA-256: da2aadb650885f91c4fe952cd873e0f6175ec4de2ba1f1f44b5e0c7c30a2c804
- Preregistration SHA-256: 866a1fdf1dd9f80edd2b43695d5d31d2db593fab3668a6f9dad44e5fa33cb213
- Evaluator script SHA-256: 77e19671ced6ae331f5c29acacfaaa1a682b9fc0d3cb1f28a2bd3edf05850967

## Pooled results

### DEV_2023

| Cost | N | Net win | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---|
| 20_BPS | 1869 | 0.27554842161583737 | -0.06070227834901026 | 0.9256488102921033 | [-0.3733083918103922, 0.03522862928798882] |
| 32_BPS | 1869 | 0.27447833065810595 | -0.13969231115950154 | 0.8400355730200525 | [-0.46434462952496053, -0.048145505612832956] |
| 40_BPS | 1869 | 0.27340823970037453 | -0.1923523330331624 | 0.78891455061986 | [-0.5217899840155913, -0.10287910253047221] |
| 50_BPS | 1869 | 0.27287319422150885 | -0.2581773603752385 | 0.7307252593993502 | [-0.6083061191831934, -0.16747891055048672] |

Acceptance gate at 32 bps: {'pooled_positions': 1869, 'symbols_with_at_least_20_positions': 15, 'mean_net_r_positive': False, 'net_pf_above_1': False, 'month_block_ci_lower_positive': False, 'sample_gate_pass': True, 'statistical_screen_pass': False}

### EXPLORATORY_2024

| Cost | N | Net win | Mean net R | Net PF | Month-block 95% CI |
|---|---:|---:|---:|---:|---|
| 20_BPS | 1881 | 0.2727272727272727 | -0.07067914848537397 | 0.9130244557027631 | [-0.32747395450714156, 0.009284276938388757] |
| 32_BPS | 1881 | 0.2727272727272727 | -0.1445073980609092 | 0.8331611544602167 | [-0.40365722921066693, -0.06190879827187565] |
| 40_BPS | 1881 | 0.2716640085061138 | -0.19372623111126602 | 0.7851923795707726 | [-0.45294488656706156, -0.11217287071084577] |
| 50_BPS | 1881 | 0.2716640085061138 | -0.25524977242421204 | 0.7303315743057772 | [-0.5243793217175544, -0.17797609710902873] |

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
- Gate.io Spot candles are a price proxy, not Tabdeal contract/mark-price execution history.

## Safety
- Research-only; no production, Mother, Risk Gate, Journal, execution or order state changed.
- No merge to main, deployment, paper activation or live orders.

"""
HES-R3 research backtest: three-regime BTC strategy.
Research only. Futures OHLC + mark-price OHLC + historical funding are required
for leveraged runs. Liquidation is a conservative approximation, not an exchange
simulator. No live execution authority.
"""
import sys
from dataclasses import dataclass, replace
from pathlib import Path
import numpy as np
import pandas as pd


@dataclass
class Cfg:
    leverage: float = 15.0
    risk_pct: float = 0.0075
    fee: float = 0.00075          # current public Gate taker fee reference; not account-specific historical evidence
    slip: float = 0.0002
    mmr: float = 0.005             # public first-tier reference; risk tier may differ
    atr_sl: float = 1.5
    tp_r: float = 1.0
    max_hold: int = 48
    min_stop_pct: float = 0.004
    daily_loss: float = 0.03
    max_consec_loss: int = 4
    cooldown_bars: int = 96
    start_equity: float = 1000.0


def ema(s, n): return s.ewm(span=n, adjust=False).mean()


def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def atr(h, l, c, n=14):
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def adx(h, l, c, n=14):
    up, dn = h.diff(), -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=h.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=h.index)
    a = atr(h, l, c, n)
    pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / a
    mdi = 100 * mdm.ewm(alpha=1 / n, adjust=False).mean() / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean()


def validate_ohlc(df, name="ohlc"):
    required = {"open", "high", "low", "close"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{name}: missing columns {sorted(missing)}")
    if not isinstance(df.index, pd.DatetimeIndex):
        raise ValueError(f"{name}: DatetimeIndex required")
    if df.index.tz is None:
        raise ValueError(f"{name}: timezone-aware timestamps required")
    if df.index.has_duplicates or not df.index.is_monotonic_increasing:
        raise ValueError(f"{name}: timestamps must be unique and increasing")
    x = df[list(required)].astype(float)
    if not np.isfinite(x.to_numpy()).all() or (x <= 0).any().any():
        raise ValueError(f"{name}: OHLC must be finite and positive")
    if (x.high < x[["open", "close"]].max(axis=1)).any():
        raise ValueError(f"{name}: high below open/close")
    if (x.low > x[["open", "close"]].min(axis=1)).any():
        raise ValueError(f"{name}: low above open/close")
    if (x.high < x.low).any():
        raise ValueError(f"{name}: high below low")
    return df


def load_csv(path):
    df = pd.read_csv(path)
    if "timestamp" not in df:
        raise ValueError("CSV requires timestamp")
    ts = df["timestamp"]
    if np.issubdtype(ts.dtype, np.number):
        unit = "ms" if ts.iloc[0] > 1e11 else "s"
        df["timestamp"] = pd.to_datetime(ts, unit=unit, utc=True)
    else:
        df["timestamp"] = pd.to_datetime(ts, utc=True)
    df = df.set_index("timestamp").sort_index()
    return validate_ohlc(df, str(path))


def synthetic(n=105_000, seed=7):
    rng = np.random.default_rng(seed)
    drift = np.repeat(rng.choice([0.00004, -0.00004, 0.0], size=n // 3000 + 1), 3000)[:n]
    ret = drift + rng.normal(0, 0.0022, n)
    close = 30000 * np.exp(np.cumsum(ret))
    open_ = np.r_[close[0], close[:-1]]
    wick = np.abs(rng.normal(0, 0.0012, n))
    high = np.maximum(open_, close) * (1 + wick)
    low = np.minimum(open_, close) * (1 - wick)
    idx = pd.date_range("2023-01-01", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": rng.uniform(100, 1000, n)}, index=idx)


def build_signals(df):
    h4 = df.resample("4h", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}
    ).dropna()
    e50, e200 = ema(h4.close, 50), ema(h4.close, 200)
    ax = adx(h4.high, h4.low, h4.close)
    mid = h4.close.rolling(20).mean()
    bbw = 4 * h4.close.rolling(20).std() / mid
    bull = (h4.close > e200) & (e50 > e200) & (ax > 25)
    bear = (h4.close < e200) & (e50 < e200) & (ax > 25)
    rng_ = (ax < 20) & (bbw < bbw.rolling(100).median())
    reg = pd.Series("none", index=h4.index)
    reg[rng_] = "range"
    reg[bull] = "bull"
    reg[bear] = "bear"
    # h4 labels are opens. Shift once so only the last CLOSED 4h bar is visible.
    reg = reg.shift(1).reindex(df.index, method="ffill").fillna("none")

    c, o, h, l = df.close, df.open, df.high, df.low
    e21 = ema(c, 21)
    r = rsi(c)
    a = atr(h, l, c)
    m = c.rolling(20).mean()
    sd = c.rolling(20).std()
    up, lo = m + 2 * sd, m - 2 * sd

    sig = pd.Series(0, index=df.index, dtype=int)
    sig[(reg == "bull") & (l <= e21) & (c > e21) & (c > o) & r.between(40, 60)] = 1
    sig[(reg == "bear") & (h >= e21) & (c < e21) & (c < o) & r.between(40, 60)] = -1
    sig[(reg == "range") & (l <= lo) & (c > lo) & (c > o) & (r < 35)] = 1
    sig[(reg == "range") & (h >= up) & (c < up) & (c < o) & (r > 65)] = -1
    return sig, reg, a, m


def backtest(df, cfg: Cfg, mark_df=None, funding_df=None, execution_df=None, candidate_map=None):
    """15m signal, next-open entry, configurable OHLC execution path; fail closed without mark data."""
    validate_ohlc(df, "signal candles")
    if execution_df is None:
        execution_df = df
    validate_ohlc(execution_df, "execution candles")
    if mark_df is None:
        raise ValueError("mark-price OHLC is required for leveraged liquidation checks")
    validate_ohlc(mark_df, "mark-price candles")
    if not execution_df.index.equals(mark_df.index):
        raise ValueError("execution and mark candles must have identical timestamps")
    if cfg.leverage <= 0 or cfg.risk_pct <= 0 or cfg.fee < 0 or cfg.slip < 0:
        raise ValueError("invalid risk/cost configuration")

    sig, reg, a, mid = build_signals(df)
    S, A, M, R = sig.values, a.values, mid.values, reg.values
    O = df.open.to_numpy()
    idx = df.index
    days = idx.normalize()
    # Map each signal candle to the lower-timeframe execution candles it contains.
    exec_groups = {k: v for k, v in execution_df.groupby(execution_df.index.floor("15min"), sort=True)}
    mark_groups = {k: v for k, v in mark_df.groupby(mark_df.index.floor("15min"), sort=True)}
    if funding_df is None:
        funding_events = {}
    else:
        f = funding_df.copy()
        if "timestamp" in f.columns:
            f["timestamp"] = pd.to_datetime(f["timestamp"], utc=True)
            f = f.set_index("timestamp")
        if not isinstance(f.index, pd.DatetimeIndex) or f.index.tz is None or "rate" not in f:
            raise ValueError("funding_df requires timezone-aware index and rate column")
        if f.index.has_duplicates or not f.index.is_monotonic_increasing:
            raise ValueError("funding timestamps must be unique and increasing")
        if not np.isfinite(f["rate"].astype(float).to_numpy()).all():
            raise ValueError("funding rates must be finite")
        funding_events = {t: float(r) for t, r in f["rate"].items()}
    deltas = execution_df.index.to_series().diff().dropna().dt.total_seconds()
    if len(deltas) and (deltas.nunique() != 1 or deltas.iloc[0] <= 0):
        raise ValueError("execution candles must have a uniform cadence")
    execution_seconds = int(deltas.iloc[0]) if len(deltas) else 900
    funding_by_bar = {}
    for ft, rate in funding_events.items():
        epoch = int(ft.timestamp()) if isinstance(ft, pd.Timestamp) else int(ft)
        bucket_epoch = (epoch // execution_seconds) * execution_seconds
        bucket = pd.Timestamp(bucket_epoch, unit="s", tz="UTC")
        funding_by_bar.setdefault(bucket, []).append((pd.Timestamp(epoch, unit="s", tz="UTC"), rate))
    eq = cfg.start_equity
    curve = np.full(len(df), np.nan)
    trades, pos = [], None
    day, day_start, blocked_day = None, eq, None
    consec, pause_until = 0, 0
    liq_dist = 1 / cfg.leverage - cfg.mmr - cfg.fee
    if liq_dist <= 0:
        raise ValueError("leverage/MMR/fee combination leaves no liquidation distance")

    def mtm(position, mark_px):
        if position is None:
            return 0.0
        return position["notional"] * (mark_px - position["entry"]) / position["entry"] * position["side"]

    def close_position(i, exit_px, reason, exit_time):
        nonlocal eq, pos, consec, pause_until, blocked_day
        s = pos["side"]
        exit_px = exit_px * (1 - cfg.slip * s)
        if reason == "LIQ":
            gross = -pos["notional"] / cfg.leverage
        else:
            gross = pos["notional"] * (exit_px - pos["entry"]) / pos["entry"] * s
        fees = pos["notional"] * cfg.fee * 2
        pnl = gross - fees + pos["funding_pnl"]
        eq += pnl
        trades.append(dict(t=exit_time, regime=pos["regime"], family=pos.get("family", "HES-R3"), side=s, pnl=pnl,
                           R=pnl / max(pos["risk"], 1e-12), reason=reason,
                           bars=i - pos["i0"], funding_pnl=pos["funding_pnl"],
                           notional=pos["notional"], risk=pos["risk"],
                           candidate_id=pos.get("candidate_id"), signal_time=pos.get("signal_time"),
                           entry_time=pos.get("entry_time")))
        consec = consec + 1 if pnl < 0 else 0
        if consec >= cfg.max_consec_loss:
            pause_until, consec = i + cfg.cooldown_bars, 0
        if eq <= day_start * (1 - cfg.daily_loss):
            blocked_day = days[i]
        pos = None

    for i in range(250, len(df)):
        if days[i] != day:
            day = days[i]
            day_start = curve[i - 1] if i > 0 and np.isfinite(curve[i - 1]) else eq
            blocked_day = None

        # Signal is from the prior fully closed 15m bar; entry occurs at this bar's first execution open.
        custom = candidate_map.get(i - 1) if candidate_map is not None else None
        has_signal = custom is not None or (candidate_map is None and S[i - 1] != 0 and not np.isnan(A[i - 1]))
        if pos is None and has_signal and i >= pause_until and blocked_day != day:
            first_exec = exec_groups.get(idx[i])
            if first_exec is not None and len(first_exec):
                if custom is not None:
                    side = 1 if custom["direction"] == "LONG" else -1
                    regime = custom.get("regime", "bull" if side == 1 else "bear")
                    family = custom.get("family", "HES_COMPARATOR")
                    entry_raw = float(first_exec.iloc[0].open)
                    entry = entry_raw * (1 + cfg.slip * side)
                    sl = float(custom["stop"])
                    tp = float(custom["target"])
                    stop_d = abs(entry - sl)
                    stop_pct = stop_d / entry
                    geometry_ok = (sl < entry < tp) if side == 1 else (tp < entry < sl)
                else:
                    side, regime, family = int(S[i - 1]), R[i - 1], "HES-R3"
                    entry_raw = float(first_exec.iloc[0].open)
                    entry = entry_raw * (1 + cfg.slip * side)
                    stop_d = cfg.atr_sl * A[i - 1]
                    stop_pct = stop_d / entry
                    sl = entry - side * stop_d
                    tp = entry + side * stop_d * cfg.tp_r
                    if regime == "range":
                        tp = M[i - 1]
                        if (tp - entry) * side < 0.8 * stop_d:
                            tp = None
                    geometry_ok = tp is not None and (tp - entry) * side > 0
                if cfg.min_stop_pct <= stop_pct < 0.6 * liq_dist and geometry_ok:
                    risk_amt = eq * cfg.risk_pct
                    notional = min(risk_amt / stop_pct, eq * cfg.leverage * 0.9)
                    if notional > 0:
                        liq = entry * (1 - side * liq_dist)
                        pos = dict(side=side, entry=entry, sl=sl, tp=tp, liq=liq,
                                   notional=notional, risk=notional * stop_pct,
                                   i0=i, regime=regime, family=family, funding_pnl=0.0,
                                   last_funding=idx[i],
                                   candidate_id=custom.get("candidate_id") if custom is not None else None,
                                   signal_time=custom.get("signal_time") if custom is not None else None,
                                   entry_time=idx[i])

        if pos is not None:
            ex = exec_groups.get(idx[i])
            mk = mark_groups.get(idx[i])
            if ex is None or mk is None or len(ex) != len(mk):
                raise ValueError(f"missing lower-timeframe execution/mark candles at {idx[i]}")
            for (t, bar), (_, markbar) in zip(ex.iterrows(), mk.iterrows()):
                if pos is None:
                    break
                s = pos["side"]
                o, hi, lo, cl = map(float, (bar.open, bar.high, bar.low, bar.close))
                mo, mhi, mlo, mcl = map(float, (markbar.open, markbar.high, markbar.low, markbar.close))
                sl_px, tp_px = pos["sl"], pos["tp"]
                exit_px, reason = None, None

                # Gaps at the bar open are resolved before funding settlement.
                if (o - sl_px) * s <= 0:
                    exit_px, reason = o, "gap_sl"
                elif (o - tp_px) * s >= 0:
                    exit_px, reason = o, "tp_gap"
                elif (mo - pos["liq"]) * s <= 0:
                    exit_px, reason = mo, "LIQ"
                else:
                    # Gate funding timestamps can be offset by seconds from candle opens.
                    # Charge if the position remains open after the bar-open gap checks.
                    for ft, rate in funding_by_bar.get(t, []):
                        if pos["last_funding"] < ft:
                            pos["funding_pnl"] += -s * pos["notional"] * rate
                            pos["last_funding"] = ft
                    # Conservative intrabar precedence: SL, daily equity stop, LIQ, then TP.
                    if (lo <= sl_px) if s == 1 else (hi >= sl_px):
                        exit_px, reason = sl_px, "sl"
                    else:
                        adverse_mark = mlo if s == 1 else mhi
                        floating_net_equity = (eq + mtm(pos, adverse_mark)
                            - pos["notional"] * cfg.fee * 2
                            - pos["notional"] * cfg.slip + pos["funding_pnl"])
                        if floating_net_equity <= day_start * (1 - cfg.daily_loss):
                            exit_px, reason = adverse_mark, "daily_loss_mark"
                        elif (mlo <= pos["liq"]) if s == 1 else (mhi >= pos["liq"]):
                            exit_px, reason = pos["liq"], "LIQ"
                        elif (hi >= tp_px) if s == 1 else (lo <= tp_px):
                            exit_px, reason = tp_px, "tp"

                # Intraday equity guard uses the adverse 5m excursion, not only closed-trade PnL.
                if exit_px is None:
                    adverse_px = lo if s == 1 else hi
                    adverse_mtm = mtm(pos, adverse_px)
                    round_trip_fees = pos["notional"] * cfg.fee * 2
                    if eq + adverse_mtm + pos["funding_pnl"] - round_trip_fees <= day_start * (1 - cfg.daily_loss):
                        exit_px, reason = adverse_px, "daily_loss"

                if exit_px is not None:
                    close_position(i, exit_px, reason, t)
                    break

            if pos is not None and i - pos["i0"] + 1 >= cfg.max_hold:
                last_bar = ex.iloc[-1]
                close_position(i, float(last_bar.close), "time", ex.index[-1])

        # Mark-to-market equity curve (not merely closed-trade equity).
        if pos is not None:
            mk = mark_groups[idx[i]]
            curve[i] = (eq + mtm(pos, float(mk.iloc[-1].close)) + pos["funding_pnl"]
                        - pos["notional"] * cfg.fee * 2 - pos["notional"] * cfg.slip)
        else:
            curve[i] = eq

        if eq <= cfg.start_equity * 0.05:
            break

    # Do not leave an open position unaccounted for at the end of the sample.
    if pos is not None:
        last_ts = idx[min(i, len(idx) - 1)]
        last_ex = exec_groups.get(last_ts)
        if last_ex is not None and len(last_ex):
            close_position(min(i, len(idx) - 1), float(last_ex.iloc[-1].close), "end_of_data", last_ex.index[-1])
            curve[min(i, len(idx) - 1)] = eq

    return pd.DataFrame(trades), pd.Series(curve, index=df.index).dropna()


def stats(tr, curve, label, start_equity=1000.0):
    if tr.empty:
        return dict(label=label, trades=0, win=np.nan, avgR=np.nan, PF=np.nan,
                    ret_pct=np.nan, maxDD_pct=np.nan, liq=0, net_pnl=0.0)
    w, l = tr[tr.pnl > 0], tr[tr.pnl <= 0]
    dd = (curve / curve.cummax() - 1).min() if len(curve) else np.nan
    gross_win = w.pnl.sum()
    gross_loss = abs(l.pnl.sum())
    return dict(label=label, trades=len(tr), win=round(100 * len(w) / len(tr), 1),
                avgR=round(tr.R.mean(), 3),
                PF=round(gross_win / gross_loss, 2) if gross_loss > 0 else np.inf,
                ret_pct=round(100 * (curve.iloc[-1] / start_equity - 1), 1) if len(curve) else np.nan,
                maxDD_pct=round(100 * dd, 1) if len(curve) else np.nan,
                liq=int((tr.reason == "LIQ").sum()), net_pnl=round(float(tr.pnl.sum()), 2))


def bootstrap_dd_probability(tr, risk_pct, dd_limit=0.30, n_sim=5000, block_len=5, seed=1):
    """Moving-block bootstrap preserves short clusters; no clipping of tail losses."""
    if len(tr) < 30:
        return np.nan
    Rs = tr.R.astype(float).to_numpy()
    if not np.isfinite(Rs).all():
        raise ValueError("non-finite trade R")
    rng = np.random.default_rng(seed)
    hit = 0
    n = len(Rs)
    blocks_needed = int(np.ceil(n / block_len))
    for _ in range(n_sim):
        chunks = []
        while len(chunks) * block_len < n:
            start = int(rng.integers(0, n))
            ix = (start + np.arange(block_len)) % n
            chunks.append(Rs[ix])
        seq = np.concatenate(chunks)[:n]
        factors = 1 + risk_pct * seq
        if np.any(factors <= 0):
            hit += 1
            continue
        e = np.cumprod(factors)
        if (e / np.maximum.accumulate(e) - 1).min() <= -dd_limit:
            hit += 1
    return hit / n_sim


def prepare_15m(execution_df):
    validate_ohlc(execution_df, "5m futures")
    out = execution_df.resample("15min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna()
    counts = execution_df["close"].resample("15min", label="left", closed="left").count()
    out = out.loc[counts[counts == 3].index]
    return validate_ohlc(out, "15m aggregated futures")


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return
    if sys.argv[1] == "--synthetic":
        df = synthetic(105_000)
        # Synthetic mode is only a code-path test; it cannot validate strategy edge.
        execution = df.copy()
        mark = df.copy()
        funding = pd.DataFrame({"rate": []}, index=pd.DatetimeIndex([], tz="UTC"))
        print("*** SYNTHETIC DATA: sanity only; results are meaningless. ***")
    else:
        df = load_csv(sys.argv[1])
        execution = load_csv(sys.argv[2]) if len(sys.argv) > 2 else df
        mark = load_csv(sys.argv[3]) if len(sys.argv) > 3 else None
        funding = None
        if len(sys.argv) > 4:
            f = pd.read_csv(sys.argv[4])
            f["timestamp"] = pd.to_datetime(f["timestamp"], utc=True)
            funding = f.set_index("timestamp").rename(columns={"r": "rate"})
    if mark is None:
        raise SystemExit("A mark-price CSV is required for leveraged research.")
    rows, base = [], None
    for lev in (5, 15, 20):
        cfg = Cfg(leverage=lev)
        tr, cv = backtest(df, cfg, mark_df=mark, funding_df=funding, execution_df=execution)
        rows.append(stats(tr, cv, f"all L={lev}x", cfg.start_equity))
        if lev == 15:
            base = (tr, cv, cfg)
    print(pd.DataFrame(rows).to_string(index=False))
    tr, cv, cfg = base
    print("\nPer regime (L=15x):")
    print(pd.DataFrame([stats(tr[tr.regime == g], cv, g, cfg.start_equity)
                        for g in ("bull", "bear", "range")]).drop(
                            columns=["ret_pct", "maxDD_pct"], errors="ignore").to_string(index=False))
    print("\nBootstrap P(DD >= 30%) with 5-trade moving blocks:")
    for rp in (0.005, 0.0075, 0.01, 0.02):
        t2, _ = backtest(df, replace(cfg, risk_pct=rp), mark_df=mark,
                         funding_df=funding, execution_df=execution)
        print(f"  risk {rp*100:.2f}%: {bootstrap_dd_probability(t2, rp):.1%}")


if __name__ == "__main__":
    main()

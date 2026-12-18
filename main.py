"""Tidepool rotation: a defensive cross-sectional strategy for hourly Solana bars.

Idea, in one paragraph: over a 72-hour window the expensive mistakes are
(1) being fully invested in the highest-beta names through a drawdown and
(2) churning, because every round trip pays the fee, the modelled slippage
and the constant-product impact of the pool.  So this bot starts only about
40% invested, tilted toward the deeper pools (SOL, WETH, JITOSOL), waits
twelve bars to learn anything, and then every eight bars re-scores the whole
universe and rotates toward the few names that clear a quality bar.  The
score rewards the 12h/24h trend and price-above-EMA, fades the most recent
6h spike (hourly crypto moves mean-revert at that horizon more often than
they continue), and penalises realised volatility, distance below the
recent high, and the pool impact a typical trade would pay.  Total exposure
scales with breadth -- how many names score positive at all -- so a broad
tape gets up to ~94% invested while a narrow or falling tape sits nearer
40% in the best names and keeps the rest in cash.  A trailing stop sells
any position that closes 8% under its 18-bar high.  Rebalances only trade
the part of a position that is more than 3.5% of equity away from target,
which keeps turnover (and therefore costs) low; sells are issued before
buys and buys are sized from cash actually on hand, because sale proceeds
cannot fund a buy in the same reply.

Everything is deterministic: fixed weights, ties broken by symbol name, no
clock, no environment, no randomness.
"""

import math
import os
import statistics
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# Blind opening weights (fraction of equity).  Sum is 0.40: the other ~60%
# stays in cash until the first scored rebalance says where it belongs.
# The opening is deliberately light -- it is bought with no signal at all,
# and the first scored rebalance is twelve bars away, so a heavy blind
# book just rides whatever the tape does in the meantime.  Cash kept back
# here is what the breadth-scaled rebalance later deploys into names that
# have actually cleared the quality bar.
OPENING = {
    "SOL": 0.080,
    "WETH": 0.080,
    "JITOSOL": 0.070,
    "RAY": 0.050,
    "WIF": 0.040,
    "POPCAT": 0.040,
    "FARTCOIN": 0.040,
}

WARM_BARS = 12          # bars of history before the first scored rebalance
REBALANCE_EVERY = 8     # bars between scored rebalances
TOP_K = 4               # most names held after a rebalance
MIN_SCORE = 0.02        # a name must clear this to be bought at a rebalance;
                        # 0.008 let merely-less-bad names in during a falling
                        # tape, and every such round trip pays fee + impact
EXPO_MIN = 0.40         # target exposure when breadth is zero
EXPO_MAX = 0.94         # target exposure when every name scores positive
WEIGHT_CAP = 0.23       # per-name cap, under the harness 25% cap
SCORE_POWER = 0.8       # how sharply target weights follow scores
BAND = 0.035            # ignore target drift smaller than this (of equity)
TRAIL_STOP = 0.08       # sell a position closing this far under its high
TRAIL_LOOKBACK = 18
BUY_SLIPPAGE_BPS = 300  # refuse to chase a gap-up open
SELL_SLIPPAGE_BPS = 10_000  # exits must fill

history = {}            # symbol -> list of closes (floats, price_scale removed)
tradable = 0            # non-warmup bars seen so far
opened = False


def closes(state, batch):
    """Fold this batch's bars into the close history."""
    for bar in batch["bars"]:
        symbol = bar["symbol"]
        scale = state.symbols[symbol]["price_scale"]
        history.setdefault(symbol, []).append(int(bar["c"]) / 10 ** scale)


def score(state, symbol):
    """Quality score for one symbol from its close history; higher is better."""
    h = history[symbol]

    def ret(n):
        return h[-1] / h[-1 - n] - 1.0 if len(h) > n else 0.0

    log_rets = [math.log(h[i] / h[i - 1]) for i in range(max(1, len(h) - 24), len(h))]
    vol = statistics.pstdev(log_rets) if len(log_rets) > 2 else 0.01

    ema = h[0]
    alpha = 2.0 / 13.0  # 12-bar EMA
    for x in h:
        ema += alpha * (x - ema)
    trend = h[-1] / ema - 1.0
    below_high = h[-1] / max(h[-24:]) - 1.0

    # Impact a $2,000 trade would pay in this pool, as a fraction.
    depth = state.depth_at(symbol)
    impact = 0.0
    if depth:
        impact = sum(2000.0 / (d / 1_000_000.0) for d in depth if d > 0)

    return (
        -0.30 * ret(6)      # fade the latest spike
        + 0.35 * ret(12)    # follow the half-day trend
        + 0.25 * ret(24)    # and the full-day trend
        + 0.60 * trend      # price above its EMA
        - 1.00 * vol        # calm names over jumpy ones
        + 0.30 * below_high  # near its high, not falling away from it
        - 0.50 * impact     # deep pools over thin ones
    )


def opening_orders(state):
    orders = []
    for symbol in sorted(OPENING):
        if state.close(symbol) is None:
            continue
        notional = int(state.equity * OPENING[symbol])
        room = state.weight_room(symbol)
        notional = min(notional, room, state.cash)
        if notional >= 1_000_000:  # harness minimum notional: 1 USDC
            orders.append({
                "side": "buy",
                "symbol": symbol,
                "notional_quote_units": notional,
                "max_slippage_bps": BUY_SLIPPAGE_BPS,
            })
    return orders


def rebalance_orders(state, stopped):
    symbols = [s for s in sorted(state.symbols) if len(history.get(s, [])) >= 13]
    if not symbols:
        return []
    scores = {s: score(state, s) for s in symbols}
    ranked = sorted(symbols, key=lambda s: (-scores[s], s))
    picks = [s for s in ranked[:TOP_K] if scores[s] > MIN_SCORE]

    breadth = sum(1 for s in symbols if scores[s] > 0) / len(symbols)
    exposure = EXPO_MIN + (EXPO_MAX - EXPO_MIN) * breadth

    targets = {s: 0.0 for s in symbols}
    if picks:
        raw = {s: max(scores[s], 0.002) ** SCORE_POWER for s in picks}
        total = sum(raw.values())
        for s in picks:
            targets[s] = min(WEIGHT_CAP, exposure * raw[s] / total)
        # Hand any cap overflow to the picks that still have room.
        overflow = exposure - sum(targets.values())
        for s in picks:
            add = min(overflow, WEIGHT_CAP - targets[s])
            if add > 0:
                targets[s] += add
                overflow -= add

    orders = []
    equity = state.equity
    # Sells first: trim or exit anything above target by more than the band.
    for symbol in symbols:
        if symbol in stopped:
            continue
        held = state.positions.get(symbol)
        if not held or held.qty <= 0:
            continue
        current = state.value(symbol, held.qty)
        excess = current - targets[symbol] * equity
        if excess > BAND * equity and current > 0:
            qty = min(held.qty, int(held.qty * excess / current))
            if qty > 0:
                orders.append({
                    "side": "sell",
                    "symbol": symbol,
                    "qty": qty,
                    "max_slippage_bps": SELL_SLIPPAGE_BPS,
                })
    # Buys, sized only from cash on hand (sale proceeds land next bar).
    cash_left = int(state.cash * 0.98)
    for symbol in picks:
        if symbol in stopped:
            continue
        held = state.positions.get(symbol)
        current = state.value(symbol, held.qty) if held else 0
        want = targets[symbol] * equity - current
        if want > BAND * equity:
            notional = int(min(want, cash_left, state.weight_room(symbol)))
            if notional >= 1_000_000:
                orders.append({
                    "side": "buy",
                    "symbol": symbol,
                    "notional_quote_units": notional,
                    "max_slippage_bps": BUY_SLIPPAGE_BPS,
                })
                cash_left -= notional
    return orders


def stop_orders(state):
    """Trailing-stop exits for positions that have rolled over."""
    orders = []
    stopped = set()
    for symbol in sorted(state.positions):
        held = state.positions[symbol]
        h = history.get(symbol, [])
        if held.qty <= 0 or len(h) < 6:
            continue
        peak = max(h[-TRAIL_LOOKBACK:])
        if h[-1] < peak * (1.0 - TRAIL_STOP):
            orders.append({
                "side": "sell",
                "symbol": symbol,
                "qty": held.qty,
                "max_slippage_bps": SELL_SLIPPAGE_BPS,
            })
            stopped.add(symbol)
    return orders, stopped


def on_batch(state, batch):
    global tradable, opened
    closes(state, batch)
    if state.warming_up:
        return []
    bar = tradable
    tradable += 1

    have_history = any(len(h) >= 13 for h in history.values())
    if not opened and not have_history:
        opened = True
        return opening_orders(state)
    opened = True

    if bar < WARM_BARS and not (bar == 0 and have_history):
        return []

    orders, stopped = stop_orders(state)
    if (bar - WARM_BARS) % REBALANCE_EVERY == 0 or (bar == 0 and have_history):
        orders += rebalance_orders(state, stopped)
    return orders[: state.hello["caps"]["max_orders_per_bar"]]


if __name__ == "__main__":
    makefun_bars.run(on_batch)

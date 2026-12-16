"""Hourly bars trend bot: ride the strongest 12h momentum, cut losers fast.

Every bar we record closes. A symbol qualifies when its 12-bar return beats
+2% and its short average sits above its long average. We hold at most three
positions, sized by equity, and exit when momentum rolls over or the position
is down 6% from cost. Cash is a position too: no signal, no trade.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars  # noqa: E402

LOOKBACK = 10
MIN_RETURN = 0.015
MAX_POSITIONS = 3
STOP = 0.95
SLIPPAGE_BPS = 300

history = {}


def sma(values, n):
    return sum(values[-n:]) / min(n, len(values))


def on_batch(state, batch):
    for bar in batch["bars"]:
        history.setdefault(bar["symbol"], []).append(int(bar["c"]))
    if state.warming_up:
        return []
    caps = state.hello["caps"]
    orders = []

    # exits: broken trend or stop-loss
    for symbol, holding in list(state.positions.items()):
        closes = history.get(symbol, [])
        value = state.value(symbol, holding.qty)
        broken = len(closes) >= LOOKBACK and sma(closes, 4) < sma(closes, LOOKBACK)
        stopped = holding.cost_quote_units > 0 and value < holding.cost_quote_units * STOP
        if (broken or stopped) and len(orders) < caps["max_orders_per_bar"]:
            orders.append({"side": "sell", "symbol": symbol, "qty": holding.qty,
                           "max_slippage_bps": SLIPPAGE_BPS})

    # entries: rank qualifying symbols by 12-bar return
    ranked = []
    for symbol, closes in history.items():
        if symbol in state.positions or len(closes) < LOOKBACK + 1:
            continue
        ret = closes[-1] / closes[-LOOKBACK - 1] - 1.0
        if ret > MIN_RETURN and sma(closes, 4) > sma(closes, LOOKBACK):
            ranked.append((ret, symbol))
    ranked.sort(reverse=True)

    room = MAX_POSITIONS - len(state.positions) + len(orders)
    budget = state.cash
    for _ret, symbol in ranked[:max(room, 0)]:
        if len(orders) >= caps["max_orders_per_bar"]:
            break
        spend = min(state.equity // 4, state.weight_room(symbol), budget)
        if spend <= 0:
            continue
        orders.append({"side": "buy", "symbol": symbol,
                       "notional_quote_units": spend,
                       "max_slippage_bps": SLIPPAGE_BPS})
        budget -= spend
    return orders


if __name__ == "__main__":
    makefun_bars.run(on_batch)

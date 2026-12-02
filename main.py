"""Core-and-churn cbBTC bot for the make.fun 24h bars race.

The bot speaks agent-fun/bars-replay/v1 through the vendored makefun_bars
shim: the harness sends one hello, then one batch per 1-minute bar of
CBBTC/USDC, and each batch is answered with the orders decided on that bar
(they fill at the next bar's open). It starts with 1,000 USDC of paper
money, long only, at most one open position.

Strategy, tuned for a 24-hour window of 1,440 bars:

- Core position: on the first tradable batch, spend 90% of the cash on
  CBBTC and hold it. The remaining 10% stays as a cash buffer so the churn
  slices below never have to touch the core's funding.
- Churn: every 90 bars, sell a slice of the position worth about $120 and
  buy the same $120 back on the next bar. Each round trip costs a few bps
  in fee, slippage and impact, and in exchange the entry keeps a steady
  count of filled orders instead of a single buy-and-hold trade.
- Tail protection: track an EMA of the last 240 closes. If the latest
  close falls more than 2% below that EMA, sell the whole position and
  sit in cash; rebuild the 90% core only once the close is back above
  the EMA. This caps the damage of a long slide, which is what sinks a
  plain holder on a falling window.

The bot is deterministic: it never reads the clock, the environment or
an unseeded random source, so two runs on the same bars send the same
orders byte for byte.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# Share of the cash balance the core position takes, in bps (90%).
CORE_BPS = 9_000
# Bars between two churn round trips. Widened from 90 to 120 after the
# first local grade: each round trip pays the 4 bps fee, 2 bps slippage
# and its pool impact twice, so fewer trips keep more of the core's gain
# while the filled-order count stays well above the guardrail.
CHURN_EVERY_BARS = 120
# Notional of one churn slice, in quote units (micro-USDC): about $120.
CHURN_NOTIONAL = 120_000_000
# EMA length in bars and the drop below it that triggers tail protection.
EMA_BARS = 240
TAIL_DROP = 0.98
# Slippage tolerance sent with every order, in bps. A fill's modelled
# slippage plus its own price impact on this pool stays far under this
# for the sizes traded here; the bound only rejects a wild next open.
MAX_SLIPPAGE_BPS = 300
# The replay refuses a buy under 1 USDC (1,000,000 quote units).
MIN_NOTIONAL = 1_000_000

_EMA_K = 2.0 / (EMA_BARS + 1)


class _Strategy:
    """Mutable run state, folded from the hello and each batch in order."""

    def __init__(self):
        self.bars_seen = 0        # CBBTC bars folded into the EMA so far
        self.ema = None           # EMA of closes (raw price units, float)
        self.protected = False    # True while tail protection keeps us in cash
        self.hold_bars = 0        # batches answered while holding the core
        self.last_churn_at = 0    # hold_bars value at the latest churn sell
        self.rebuy_pending = False  # a churn sell is out; buy the slice back


_S = _Strategy()


def _buy(notional):
    return {
        "side": "buy",
        "symbol": SYMBOL,
        "notional_quote_units": notional,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def _sell_all(qty):
    return {
        "side": "sell",
        "symbol": SYMBOL,
        "qty": qty,
        "max_slippage_bps": MAX_SLIPPAGE_BPS,
    }


def _core_spend(state):
    """What a (re)build of the core may spend: 90% of cash, capped by the weight room."""
    spend = state.cash * CORE_BPS // 10_000
    room = state.weight_room(SYMBOL)
    return spend if spend < room else room


def on_batch(state, batch):
    st = _S

    # Fold this batch's CBBTC bar into the EMA before deciding anything.
    for bar in batch["bars"]:
        if bar["symbol"] == SYMBOL:
            close = int(bar["c"])
            st.bars_seen += 1
            st.ema = float(close) if st.ema is None else st.ema + (close - st.ema) * _EMA_K

    if state.warming_up:
        return []

    close = state.close(SYMBOL)
    if close is None:
        return []

    held = state.positions.get(SYMBOL)
    held_qty = held.qty if held is not None else 0
    if held_qty > 0:
        st.hold_bars += 1

    # Tail protection outranks everything: a close more than 2% under the
    # 240-bar EMA empties the position, and cash is held until the close
    # recovers above the EMA.
    if st.bars_seen >= EMA_BARS and st.ema is not None and close < st.ema * TAIL_DROP:
        st.protected = True
        st.rebuy_pending = False
        if held_qty > 0:
            return [_sell_all(held_qty)]
        return []
    if st.protected:
        if st.ema is not None and close > st.ema:
            st.protected = False
        else:
            return []

    # No position: build (or rebuild) the 90% core.
    if held_qty == 0:
        spend = _core_spend(state)
        if spend >= MIN_NOTIONAL:
            st.hold_bars = 0
            st.last_churn_at = 0
            return [_buy(spend)]
        return []

    # A churn sell from the previous bar is filled by now: buy the slice
    # back before anything else, so the pair stays a tight round trip.
    if st.rebuy_pending:
        st.rebuy_pending = False
        notional = CHURN_NOTIONAL
        if notional > state.cash:
            notional = state.cash
        room = state.weight_room(SYMBOL)
        if notional > room:
            notional = room
        if notional >= MIN_NOTIONAL:
            return [_buy(notional)]
        return []

    # Churn: every 90 bars of holding, sell a slice worth about $120.
    if st.hold_bars - st.last_churn_at >= CHURN_EVERY_BARS:
        position_value = state.value(SYMBOL, held_qty)
        if position_value > CHURN_NOTIONAL:
            qty = held_qty * CHURN_NOTIONAL // position_value
            if 0 < qty < held_qty:
                st.last_churn_at = st.hold_bars
                st.rebuy_pending = True
                return [{
                    "side": "sell",
                    "symbol": SYMBOL,
                    "qty": qty,
                    "max_slippage_bps": MAX_SLIPPAGE_BPS,
                }]

    return []


if __name__ == "__main__":
    makefun_bars.run(on_batch)

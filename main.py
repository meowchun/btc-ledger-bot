"""Deterministic momentum bot for make.fun BTC Ledger (agent-fun/btc-ledger/v1).

Trades ETH, SOL and RAY against BTC on 15-minute candles quoted in pBTC.
Python 3.13, standard library only. No network, no clock, no randomness.

Protocol: one JSON candle per line on stdin, exactly one JSON decision
per line on stdout, flushed immediately, exit at EOF.

Strategy (see STRATEGY.md):
  * 32-bar warmup per asset: collect closes before trading.
  * Buy 30% of total holdings when the close is up >= 0.8% versus the
    close 32 bars ago and the asset is not already held.
  * Sell 100% when the close is down >= 2.0% versus that reference,
    or when it has fallen > 3% from its recent (32-bar) peak.
  * 12-bar cooldown after a sell before buying the same asset again.
  * Orders fill at the open of the asset's next candle, so a pending
    order is only marked filled when the next line for that asset
    arrives at exactly t + 15 minutes; a later line means rejection.
  * All price comparisons use exact integer (pBTC) arithmetic.
  * Unparseable lines are answered with hold and change no state.
"""

import json
import sys

STEP_MS = 15 * 60_000
WARMUP = 32
BUY_PCT = 30
SELL_PCT = 100
BUY_NUM = 1008   # close >= ref * 1008 / 1000  <=>  up >= 0.8%
BUY_DEN = 1000
SELL_NUM = 98    # close <= ref * 98 / 100    <=>  down >= 2.0%
SELL_DEN = 100
PEAK_NUM = 97    # close <= peak * 97 / 100   <=>  down > 3% from peak
PEAK_DEN = 100
COOLDOWN_BARS = 12

HOLD = {"action": "hold"}


class AssetState:
    """Per-asset state: closes seen so far, held flag, pending order,
    and bars elapsed since the last sell."""

    __slots__ = ("closes", "held", "pending", "bars_since_sell")

    def __init__(self):
        self.closes = []          # closes of previous valid lines, oldest first
        self.held = False
        self.pending = None       # None or ("buy"/"sell", t of decision line)
        self.bars_since_sell = None  # None until the first sell

    def resolve_pending(self, t):
        """A pending order filled only if this line is the very next step."""
        if self.pending is not None:
            if t == self.pending[1] + STEP_MS:
                self.held = self.pending[0] == "buy"
            # Otherwise the order was rejected: held is unchanged.
            self.pending = None

    def reference(self):
        """Close 32 bars ago, or None while still warming up."""
        if len(self.closes) >= WARMUP:
            return self.closes[-WARMUP]
        return None

    def recent_peak(self, close):
        window = self.closes[-WARMUP:]
        peak = close
        for c in window:
            if c > peak:
                peak = c
        return peak


def _valid_price(value):
    return (
        isinstance(value, str)
        and value.isascii()
        and value.isdigit()
        and 0 < len(value) <= 20
    )


def decide(state, line):
    """Return the decision dict for one raw input line.

    `state` maps asset -> AssetState and is mutated only by valid lines.
    Bad lines return hold and change nothing.
    """
    try:
        msg = json.loads(line)
    except (ValueError, RecursionError):
        return HOLD
    if not isinstance(msg, dict):
        return HOLD
    asset = msg.get("asset")
    t = msg.get("t")
    close_s = msg.get("close")
    if not isinstance(asset, str) or not asset or type(t) is not int:
        return HOLD
    if not _valid_price(close_s):
        return HOLD

    close = int(close_s)
    view = state.setdefault(asset, AssetState())
    view.resolve_pending(t)
    if view.bars_since_sell is not None:
        view.bars_since_sell += 1

    ref = view.reference()
    peak = view.recent_peak(close)
    prev = view.closes[-1] if view.closes else None
    view.closes.append(close)

    if ref is None:
        return HOLD

    # Sell first: protect capital on a down move or a fall from the peak.
    if view.held:
        down_vs_ref = close * SELL_DEN <= ref * SELL_NUM
        down_vs_peak = close * PEAK_DEN <= peak * PEAK_NUM
        if down_vs_ref or down_vs_peak:
            view.pending = ("sell", t)
            view.bars_since_sell = 0
            return {"action": "sell", "pct": SELL_PCT}
        return HOLD

    # Buy only when not held, not in the post-sell cooldown, and not
    # while an order is already pending (pending is None here by
    # construction after resolve_pending, kept as a guard).
    if view.pending is not None:
        return HOLD
    if view.bars_since_sell is not None and view.bars_since_sell < COOLDOWN_BARS:
        return HOLD
    up_vs_ref = close * BUY_DEN >= ref * BUY_NUM
    # Secondary trigger: a sharp one-bar jump on top of a non-negative
    # 32-bar trend also counts as momentum.
    sharp_jump = (
        prev is not None
        and close * 1000 >= prev * 1015
        and close >= ref
    )
    if up_vs_ref or sharp_jump:
        view.pending = ("buy", t)
        return {"action": "buy", "pct": BUY_PCT}
    return HOLD


def main():
    state = {}
    src = sys.stdin.buffer
    out = sys.stdout
    while True:
        raw = src.readline()
        if not raw:
            return
        line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
        out.write(json.dumps(decide(state, line), separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()

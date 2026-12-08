"""Unit tests for main.py. Run with:
PYTHONDONTWRITEBYTECODE=1 python3.13 tests/test_bot.py
or: PYTHONDONTWRITEBYTECODE=1 python3.13 -m pytest tests/
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from main import decide  # noqa: E402

T0 = 1796000000000  # arbitrary ms timestamp
STEP = 15 * 60_000


def line(asset, t, close, open_=None):
    return json.dumps(
        {
            "asset": asset,
            "t": t,
            "open": str(open_ if open_ is not None else close),
            "high": str(close),
            "low": str(close),
            "close": str(close),
            "volume": "0",
        },
        separators=(",", ":"),
    )


def feed(state, asset, closes, t0=T0):
    return [decide(state, line(asset, t0 + i * STEP, c)) for i, c in enumerate(closes)]


def test_hold_during_warmup():
    state = {}
    out = feed(state, "ETH", [1000] * 32)
    assert all(d == {"action": "hold"} for d in out), out


def test_buy_on_up_move():
    state = {}
    # 32 flat bars, then a bar up 1% vs the close 32 bars ago.
    out = feed(state, "ETH", [1000] * 32 + [1010])
    assert out[-1] == {"action": "buy", "pct": 30}, out


def test_no_buy_below_threshold():
    state = {}
    out = feed(state, "ETH", [1000] * 32 + [1005])  # +0.5% < 0.8%
    assert out[-1] == {"action": "hold"}, out


def test_sell_on_down_move_after_fill():
    state = {}
    feed(state, "ETH", [1000] * 32 + [1010])  # buy decided on last line
    # Next line at exactly t+15min: buy fills, price still up -> hold.
    out = decide(state, line("ETH", T0 + 33 * STEP, 1010))
    assert out == {"action": "hold"}, out
    # Then a bar down >=2% vs the 32-bar reference (1000 -> 980).
    out = decide(state, line("ETH", T0 + 34 * STEP, 980))
    assert out == {"action": "sell", "pct": 100}, out


def test_sell_on_fall_from_peak():
    state = {}
    feed(state, "ETH", [1000] * 32 + [1010])
    decide(state, line("ETH", T0 + 33 * STEP, 1100))  # buy fills, peak 1100
    # 1060 is down 3.6% from peak 1100, but only +6% vs ref 1000:
    # peak rule alone must trigger the sell.
    out = decide(state, line("ETH", T0 + 34 * STEP, 1060))
    assert out == {"action": "sell", "pct": 100}, out


def test_rejected_order_when_next_line_late():
    state = {}
    feed(state, "ETH", [1000] * 32 + [1010])  # buy decided
    # Next line arrives 30 min later at a flat price: order rejected,
    # not held, and the flat price is no new buy signal.
    out = decide(state, line("ETH", T0 + 34 * STEP, 1000))
    assert out == {"action": "hold"}, out
    # Not held, so a later down bar must not sell.
    out = decide(state, line("ETH", T0 + 35 * STEP, 900))
    assert out == {"action": "hold"}, out


def test_cooldown_after_sell():
    state = {}
    feed(state, "ETH", [1000] * 32 + [1010])
    decide(state, line("ETH", T0 + 33 * STEP, 1010))  # fill
    decide(state, line("ETH", T0 + 34 * STEP, 980))  # sell
    # Price jumps back up immediately, but cooldown blocks buying.
    out = decide(state, line("ETH", T0 + 35 * STEP, 1100))
    assert out == {"action": "hold"}, out


def test_hold_on_bad_line():
    state = {}
    assert decide(state, "not json") == {"action": "hold"}
    assert decide(state, '{"asset": 1}') == {"action": "hold"}
    assert decide(state, "") == {"action": "hold"}
    assert decide(state, line("ETH", T0, 1000)[:-5]) == {"action": "hold"}
    # Bad lines change no state: a fresh warmup still holds.
    assert decide(state, line("ETH", T0, 1000)) == {"action": "hold"}


def test_determinism():
    def run():
        state = {}
        closes = [1000 + (i % 7) * 10 for i in range(60)]
        return feed(state, "ETH", closes) + feed(state, "SOL", closes)

    assert run() == run()


def test_assets_are_independent():
    state = {}
    feed(state, "ETH", [1000] * 32 + [1010])  # ETH buys
    # SOL is still warming up and must hold.
    out = decide(state, line("SOL", T0, 500))
    assert out == {"action": "hold"}, out


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn()
        print("PASS", fn.__name__)
    print(f"{len(tests)} tests passed")

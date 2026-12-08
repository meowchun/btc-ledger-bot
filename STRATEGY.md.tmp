# Strategy — BTC Ledger bot

Deterministic momentum bot trading ETH, SOL and RAY against BTC on
15-minute candles quoted in pBTC. Python 3.13, standard library only.
No network, no clock, no randomness; all price comparisons are exact
integer arithmetic on the pBTC strings.

## State per asset

Each asset (ETH, SOL, RAY) is tracked independently:

- `closes`: the closes of all previous valid candles for that asset.
- `held`: whether a buy for that asset has filled and not yet been sold.
- `pending`: an order decided on the previous line, awaiting its fill.
- `bars_since_sell`: bars elapsed since the last sell (cooldown clock).

## Warmup

No trade is made until 32 previous closes have been collected for an
asset. The reference price is then the close 32 bars ago.

## Buy

Buy 30% of total holdings when the asset is not held and:

- the current close is up at least 0.8% versus the close 32 bars ago
  (`close * 1000 >= ref * 1008`), or
- the close jumped at least 1.5% in a single bar while the 32-bar
  trend is non-negative (a sharp momentum confirmation).

No buy is issued while an order for that asset is pending, or within
12 bars after a sell of that asset (cooldown).

## Sell

Sell 100% when the asset is held and either:

- the current close is down at least 2.0% versus the close 32 bars
  ago (`close * 100 <= ref * 98`), or
- the current close has fallen more than 3% from its recent peak
  (the highest close in the last 32 bars including the current one,
  `close * 100 <= peak * 97`).

Selling 100% closes the whole position; the sell also starts the
12-bar buy cooldown for that asset.

## Fills

An order fills at the open of the asset's next candle. The bot only
marks an order filled when the next line for that asset arrives at
exactly `t + 15 minutes`. If the next line is later (no candle at the
next step), the order was rejected and the held flag is unchanged.
An order decided on the last step never fills.

## Robustness

- A line that is not valid JSON, or that lacks a string asset, an
  integer `t`, or a valid integer-string `close`, is answered `hold`
  and changes no state.
- The bot reads lines until EOF, answers each with exactly one JSON
  decision (`hold`, `buy` with pct 30, or `sell` with pct 100),
  flushes every line, writes nothing else to stdout, and exits at EOF.

## Why this shape

The score is final BTC times (1 − worst drawdown), so the bot must
both catch sustained up-moves and cut losses quickly. A 32-bar
(8-hour) momentum window filters one-candle noise, the 0.8% buy
threshold requires a real move, and the two sell triggers (2% versus
the reference, 3% from the peak) cap drawdowns. Buying only 30% per
asset limits exposure to any single asset, and the cooldown stops
whipsaw re-entries right after a stop-out.

# Strategy log

Everything here is paper testing. No real money was bet.

There are two kinds of data, kept apart:

- **Past games (downloaded).** Price history from the Kalshi and Polymarket APIs, in **1-minute price bars**. The limit-order tests also used individual trades, which have timestamps to the second. This data is **not** per second, and it has no full order book (how many contracts were for sale at each price). As far as we know, neither site offers per-second order book history.
- **Live games (recorded with the API).** Order books streamed over WebSocket, updated to the millisecond. So far this is **one night: Dec 16, 13 NBA games.**

## A. Past games (downloaded, 1-minute bars)

| Strategy | Data | Result | Worked? | Why |
|---|---|---|---|---|
| Two-sided hedge, both bets at ≤47.6¢, market orders | 1,860 NBA, NHL, college basketball and tennis games, Nov 10 to Dec 15 | −4.3% | No | A completed pair pays about 1–5¢ after fees, but when the second bet never fills you are stuck holding one side and lose up to 47¢. Misses happen too often to be covered by the small wins. |
| Same hedge, live games only | 583 games matched on both sites, last 35 days | −2.7% | No | Same reason. Liquid live games help a little, not enough. |
| Halftime start, game still close | Same games | −6.6% | No | By halftime there is less game left for the price to swing back, so the second bet fills less often. |
| Tennis, one site and across sites | Tennis matches, last 35 days | Cross-site live-only −7.3% | No | Fewer big swings back and forth, and some Polymarket tennis prices were bad data (removed). |
| Hedge with limit orders | Same games, using trade prints | Positive only if every touch of our price counts as a fill | No (realistically) | Limit orders tend to fill when the price is moving against you. Under realistic queue rules the gain disappears. |
| Liquidity and blowout filters (64 combinations) | Same games, split into earlier days to pick filters and later days to test them | None made money on the later test days | No | Filters that looked good on the earlier days were fitting luck. They did not hold up on new days. |
| 47¢ hedge on full NBA history | 1,871 NBA games | About −$3 to −$4 per game at 100 contracts | No | Same as above, over a much bigger sample. This is the most reliable number we have for the hedge. |
| Big favorite at tip-off (≥85¢) | 1,871 NBA games | +$1.33 per game on older seasons, +$5.47 this season | Unproven | Positive, but within the margin of error, so it could be luck. |
| Buy 90–99¢ favorites, all Polymarket markets | Polymarket markets that ended since Jan 2024: 4,860 bets at 1 day before the end, 1,711 at 7 days, 931 at 30 days | −2.3% (1 day), −1.2% (7 days), about 0% (30 days) | No | Favorites are already priced about right. The fee and 1¢ of slippage take the rest. These were bets days before a market closed, not during games. |

## B. Live games (recorded with the API, Dec 16, 13 NBA games)

| Strategy | Money spent | Result | Return | Worked? | Why |
|---|---|---|---|---|---|
| Hedge from tip-off, 47¢, strict fills | $897.68 | +$7.11 (+$2.32 with maker fee) | +0.3% | Not shown | About break-even. One night is too little to tell. |
| Hedge from tip-off, 47¢, optimistic fills | $945.12 | +$60.11 | +5.8% | Not shown | Assumes our orders fill as soon as anyone trades at our price, which is the best case. |
| Hedge from tip-off, 48¢ | $958.44 | +$46.36 | +4.3% | Not shown | Good night, but the 1,871-game history test says this hedge loses over time. Likely luck. |
| Halftime hedge | — | −$21.50 (47¢), −$24.50 (48¢) | — | No | Same as in past games: too little game left. Dropped. |
| 25¢ sell rule | $707.94 | −$66.78 | −9.4% | No | Selling the first bet once it falls to 25¢ locks in the loss on games that would have swung back. |
| Lock 1¢ profit on either site | $1,125.61 | −$25.61 | −2.3% | No | Fees take most of a 1¢ edge, and the one-sided misses still lose. |
| Big favorite at tip-off | $177.47 | +$22.53 | +12.7% | Unproven | Only 2 bets. Far too few to mean anything. |
| Buy both sides across sites for under $1 | — | 55 chances, typically lasting 68 ms, only 2 lasted 1 second or more | — | No (by hand) | They vanish far faster than a person, or a scan, can act. |

**Main takeaway:** past games say the hedge loses money. One live night showed small gains, which is most likely luck. "Big favorite at tip-off" is the only idea that is positive in both groups, and it is unproven in both.

## C. Practice bets (Polymarket live prices, logged Dec 15)

461 fake $10 bets on favorites at live Polymarket prices, one scan. As of Dec 17: 119 finished, 114 won and 5 lost, **−$5.02 on $1,190 (−0.4%)**. 342 are still open. Why: at 90–99¢ each loss wipes out 10 or more wins, so a 96% win rate can still lose money.

## Still to do

- Record more live nights before trusting any live result.
- Test buying a team during a game once it reaches 90¢ or more. Not tested yet.

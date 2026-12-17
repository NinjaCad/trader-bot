# Sports and seasons to download next (Kalshi public trade history, by the second)

Counted 2026-12-17 with `hedge/season_survey.py`. "Games" = all listed games that month range, some thinly traded.
Seasons are grouped by calendar month, so a few preseason or late games may be included.

| Order | Sport and season | Months | Games | Why |
|---|---|---|---|---|
| 1 | NFL 2025 season | Sep 2025 - Jan 2026 | 284 | Most money traded per regular-season game, so prices are the most realistic |
| 2 | NBA 2025-26 | Oct 2025 - Jun 2026 | 1,363 | A full season to confirm or reject what the last 37 days show |
| 3 | MLB 2026 | Mar - Oct 2026 | 2,488 (sample 600 first) | Busy markets and a very different scoring pattern |
| 4 | WNBA 2026 | Apr - Nov 2026 | 368 | Basketball again, but different teams and traders |
| 5 | NHL 2025-26 | Oct 2025 - Jun 2026 | 1,429 (sample 500) | Low scoring: late goals can sink a big favorite |
| 6 | College football 2025 and 2026 | Aug 2025 - Dec 2026 | 2,579 (sample 600) | Many lopsided games, so many big favorites |
| 7 | Men's college basketball 2025-26 | Nov 2025 - Apr 2026 | 5,283 (4,350 with 100k+ contracts; sample 600) | Many lopsided games |
| 8 | ATP and WTA tennis 2026 | Jan - Dec 2026 | 8,084 (sample 800) | No clock, so comebacks work differently. Actual start times are uncertain |
| 9 | UFC 2026 | Jan - Dec 2026 | 651 | One punch can end it. Needs actual fight start times |
| 10 | Soccer: Premier League 2025-26, World Cup 2026 | Aug 2025 - Jul 2026 | 484 | A draw is a third outcome, so it needs its own rules |

Skip for now: women's college basketball, CS2, Valorant and boxing (most games are thinly traded).

Notes
- Kalshi's history for these sports starts around April-May 2025, so 2024-25 seasons are not available in full.
- Older games (seen on games from Dec 2025 and Apr 2026) have no scheduled start time in Kalshi's data; `hedge/season_fetch.py` adds the real tip-off from ESPN's play-by-play (NBA so far).
- Keep one full season per sport unused while choosing rules, then test the final rule on it once.

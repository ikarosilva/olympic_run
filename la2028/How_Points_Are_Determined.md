# How points are determined

This explains how the LA 2028 race site (https://ikarosilva.github.io/olympic_run/) turns
tournament results into ranking points and a projected Olympic Ranking. It is our own
calculation, not an official FIVB or IOC ranking.

Rules source: IOC "LA28 Qualification System - Beach Volleyball", version 10 July 2026
(https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/VBV-LA28-Qualification-System.pdf).

## 1. Where the points come from

- **Official points:** for each team and event, the FIVB ranking points recorded in VIS (FIVB's
  results system, the source behind fivb.com rankings), field `EarnedPointsTeam`. When VIS has
  them, they are always used, and they replace any estimate.
- **Estimated points ("est."):** while an event is running, or before FIVB has posted its points,
  a team's place is known but its official points are not. We then look the place up in that
  event format's points table, if we have one.
  - A table is first recorded as **unverified**. After the event is final we compare every place
    with the official VIS points. Only if all places match is the table marked **verified**.
  - Points from an unverified table are shown on the plot (hollow markers, "est.") but are not
    used in the ranking.
  - An event format with no recorded table gets no estimate: the place is shown, the points stay
    blank. Missing points are never treated as zero.

### Beach Elite 2026 table (`beach_elite_2026_v1`, unverified)

From the Beach Elite Itapema 2026 Specific Competition Regulations (p. 9). Points are per athlete;
a team gets double.

| Place | Per athlete | Per team |
|---|---:|---:|
| 1st | 600 | 1200 |
| 2nd | 510 | 1020 |
| 3rd | 465 | 930 |
| 4th | 420 | 840 |
| 5th | 330 | 660 |
| 9th | 240 | 480 |
| 17th | 195 | 390 |
| 25th | 150 | 300 |
| 33rd | 128 | 256 |

Format: 32-team main draw in 8 pools of 4 (pool 4th = 25th), then a 24-team single-elimination
playoff (round-of-24 losers = 17th). Qualification losers = 33rd. Status: to be checked against
the official Itapema (9582 men, 9583 women) points after the finals.

## 2. During a live event: floor and ceiling

For a format whose structure we know, each team still playing gets:
- **floor:** the place it would get if it lost every remaining match;
- **ceiling:** the best place still open (1st while it can still win the event).

The plot and table show a team still in at its floor (for example "≥480 est." for a guaranteed
9th in Beach Elite) and rank it with teams on the same points. A finished team has floor = ceiling
= its final place.

## 3. Which events count

- **Counted:** 2027 FIVB World Championships; Beach Pro Tour Elite and Challenge (IOC PDF p. 3);
  and the Beach World Series (assumption, setting `COUNT_WORLD_SERIES`; the PDF does not name it).
- **Not counted:** Futures, continental and zonal tours, national tours, continental
  championships, Q-Series. The PDF names these only for other quota routes or eligibility.
- **Open question:** the PDF says the Olympic Ranking is "based on the FIVB Ranking Points"
  without listing every event type. For Paris 2024, FIVB also counted Futures, Beach Pro Tour Finals and
  continental finals (`la2028/output/validate_paris.md`). The first official LA28 ranking will show whether that applies again.

## 4. From event points to a team total

- A **team** is a fixed pair of players (sorted pair of VIS player ids). A new partnership starts
  from zero.
- **Window:** events from 1 November 2026 (inferred from the PDF's tie-break rules) until the
  ranking cut-off, which the PDF gives as a date between 29 February and 31 March 2028 (TBC).
  Until FIVB sets it, events on or after 29 February 2028 are left out.
- **Total:** the sum of the team's best 12 results. Best 12 is the Paris 2024 rule; the LA28 PDF
  does not set a number, so this is a setting (default 12).
- **Minimum events:** a team needs at least 8 counted events (2027 Worlds and Beach Pro Tour
  Elite/Challenge) to be eligible (PDF p. 3). Early in the season nobody can have 8 yet.

## 5. Ties (PDF p. 4)

1. Higher total points from 1 November 2026.
2. More events played.
3. Higher best single result, then second best, and so on.
4. If still tied, FIVB draws lots. We flag that case instead of guessing.

## 6. From the ranking to projected Olympic places

Per gender, 14 places come from the Olympic Ranking. We apply, in order:
- teams already qualified by another route (continental, World Championships, host) take no
  ranking place and are marked ★;
- **max 2 teams per NOC**; the USA host place counts as one of the USA's two. A third team is
  marked ✗ and skipped, and the next eligible team moves up;
- one quota place per athlete.

The projected cut is the points of the last team inside the 14 places.

## 7. Checks against official results

- **Per event:** once an event is final, our places and the official VIS points are compared
  (this is how a table becomes verified).
- **Overall:** FIVB has not published an LA28 Olympic Ranking yet. When it does, every run compares
  our ranks and points with it and reports differences. A change on the fivb.com Olympic ranking
  page is also flagged.
- **Method check:** the same code, run with the Paris 2024 rules, reproduces FIVB's published
  10 June 2024 ranking (top 30, both genders, points and positions).

See also "How the ranking updates" in `la2028/PLAN.md` for when the site updates.

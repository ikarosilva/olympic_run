# LA28 Olympic Ranking race: plan

Goal: one plot per gender showing the race for the 14 Olympic Ranking places for LA28 beach
volleyball, updated after each event, in the style of the Paris 2024 notebook (`road2paris.ipynb`).

Rules source: https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/VBV-LA28-Qualification-System.pdf (version 10 July 2026).
Not stored in the repo (IOC copyright); keep a local copy in `.cache/docs/VBV-LA28-Qualification-System.pdf`, which is gitignored.
Rule constants already coded in `la2028/rules.py`.

## TODO (updated 12 Dec 2026)

Open, in order:
- [ ] Itapema (9582 men, 9583 women): after both draws are final (status 7 or 8, every team
      with `EarnedPointsTeam`), run the points check. If every place matches, mark
      `beach_elite_2026_v1` verified in a separate commit; if not, report the differences.
- [x] Freeze Itapema into the archive once both draws are final. The freeze job does
      this on the `data` branch; it is not a manual commit.
- [x] Automatic freeze (owner approved 12 Dec 2026). The `freeze` job writes each final
      counted event to the `data` branch, same files and manifest as the manual freeze.
      Only that job has `contents: write`. A frozen file is never overwritten. If VIS
      later differs, the original stays, the new copy goes under `revisions/<date>/`,
      and the job summary reports the difference.
- [ ] Phone readability: show the team table on the page as HTML text (from the same data)
      instead of only inside the PNG, so it reflows on small screens. Keep the locked plot layout.
- [ ] Archive, team height: add each player's height (cm) from VIS player data and the
      team's average height to `teams.csv` (keyed by player id). Missing height stays blank;
      the team average is blank unless both heights are known. Say which VIS field is used.
- [ ] Archive, team age: each player's age in whole years at the event's start date, and the
      team's average age, in `teams.csv`. Compute it from the VIS birth date but store only the
      age, never the birth date itself (the repo is public). Missing stays blank.
- [ ] Archive, match summary for every Beach Elite match: team ids (team_a_key, team_b_key),
      winner_key, total number of sets, and average points per set (per team and both teams
      together), derived from the set scores already in `matches.csv`. Unplayed or forfeited
      matches are flagged, not counted as zero.
- [x] Team table: "Points" column (best 12, " est." when estimated, "—" when unknown).
      The event column stays while an event is in focus and is dropped when none is.
- [x] Team table: ✗ marks every team certainly out on the country limit (2 per NOC, 1 for
      the USA), above or below the cut. A tie marks none of the tied teams. ★ never counts
      and is never ✗. Legend updated.
- [x] Projected cut row sits after the 14th team that takes a place (skipped ✗, ★ and
      shared-athlete teams above it are extra rows). A tie that straddles the cut stays
      above the line. No cut row when no points are counted.
- [x] Team table: the standalone "USA host place" line is removed. The legend covers it.
- [x] Team table: the event column header is the event's short name, at most 15 characters
      ("Elite Itapema", "WS Dubai", "Elite J. Pessoa", "Worlds NL").
- [x] Team table: the event cell shows the place, then that event's points ("9th · 480",
      "in · ≥840"). Place only when the points are unknown, never 0.
- [x] Table fit: five columns do not fit three blocks at 18 pt, even at full width. The table
      first widens left of the plot, and if that is not enough it uses one block fewer (two
      taller blocks). A test fails if any text runs off the figure.
- [ ] Optional: send the site link to the audience.
- [ ] Match analytics (what decides who wins): plan and not-yet-built items in `la2028/analytics.md`.

Owner, outside the repo:
- [ ] Delete the local backup mirrors that still hold the pre-rewrite history once the new
      history has been live for a while. Never push from them.

Watched automatically (no action unless flagged):
- FIVB LA28 Olympic Ranking: `check_official.py` reports "not published yet" until VIS
  returns a list, and flags a change on the fivb.com Olympic ranking pages.
- Public repos: GitHub disables scheduled workflows after 60 days without repo activity.
  Pushes and the push trigger keep it active; if the site stops updating, check Actions.

## How the ranking updates

For the points rules themselves, see `How_Points_Are_Determined.md`.

Automatic (no action needed):
- When: every day at 06:17 UTC (1:17 AM US Eastern in winter, 2:17 AM in summer), on every
  push to `main` (markdown-only pushes are skipped), and on demand with "Run workflow"
  (Actions -> LA28 update). Use "Run workflow", not "Re-run": a re-run repeats an old commit.
- Each run:
  1. Fetches results from VIS. Finished events are cached permanently; running events are
     fetched again.
  2. Gives each team its points per event: official VIS points once FIVB publishes them;
     before that, an estimate ("est.") from that event format's points table.
  3. Ranks teams by their best 12 results since 1 Nov 2026 (window start inferred from the
     LA28 tie-break rules; best 12 is the Paris rule, the LA28 PDF sets no number).
  4. Applies the Olympic rules: max 2 teams per NOC (the USA host place counts as one), teams
     already qualified by another route take no ranking place, one place per athlete; then
     projects the 14 Olympic Ranking places.
  5. Redraws the plots and publishes the site (https://ikarosilva.github.io/olympic_run/).
  6. Reads frozen events from the `data` branch. The `freeze` job then commits any
     counted event that is now final. Those commits are automatic and are not on
     `main`. If VIS later disagrees with a frozen event, the original stays and the
     new copy is reported as a revision.
- Counted events: 2027 World Championships, Beach Pro Tour Elite and Challenge, and the Beach
  World Series (assumed; `COUNT_WORLD_SERIES`). Not counted: Futures, continental and national
  tours (the LA28 PDF names them only for other quota routes). Open question: whether FIVB
  Ranking Points from other events count; the first official FIVB ranking will show it.

Not automatic:
- New points tables: an event format we have not verified stays "est." until its table is
  checked against official results and marked verified (Itapema / beach_elite_2026_v1 first).
  The archive itself is automatic: see step 6 above.
- Official FIVB Olympic ranking: not published yet. Once it is, `check_official.py` compares
  ranks and points on every run and reports differences (they do not fail the run).

Limitation: during a live event the site updates once a day (plus on pushes). A more frequent
schedule on event days only is possible if wanted.

## Status (11 Dec 2026)

- Done: timeline plot (`la2028/plot_timeline.py`), VIS client (`la2028/vis.py`), rules constants.
- Beach Elite Itapema (10-13 Dec 2026) is the first counting event since 1 Nov 2026 in the VIS calendar,
  so the ranking plots will be nearly empty until 2027. On 11 Dec 2026 both draws were still
  status 6, with no official rank or points, so the pending places were left as they were.
- FIVB has not published an LA28 Olympic Ranking yet (`GetBeachOlympicSelectionRanking` returns nothing
  for dates after June 2024). We compute our own from event results.

## Branches

`LA2028` is the working branch. `main` is what the scheduled workflow runs.
`PAR2024` stays at the Paris 2024 commit and is not updated by this work.
After a task's tests pass, fast-forward `main` to `LA2028` with
`git merge --ff-only`. Never force-push. If the fast-forward fails, stop.

## Qualification format (per gender, 24 teams)

| Route | Places | When |
|---|---|---|
| Continental Championships / Tour Finals | 5 | 1 Aug - 15 Nov 2026 (already played) |
| World Championships (Netherlands) | 1 | 13-22 Aug 2027 |
| Olympic Ranking | 14 | cut-off between 29 Feb and 31 Mar 2028 (TBC) |
| Olympic Q-Series (Shanghai, Montreal, Orlando) | 3 | May - June 2028 |
| Host (USA) | 1 | guaranteed |

Max 2 teams per NOC. An athlete can win at most one quota place.

## Data needs

All from the FIVB VIS web service: `GET https://www.fivb.org/Vis2009/XmlRequest.asmx?Request=<xml>`.
Send `Accept: application/json` for JSON (some request types are XML only and return a `NotInJson` error;
drop the header for those). Public but undocumented: cache responses and keep request volume low.

| Need | VIS request | Verified |
|---|---|---|
| Counting events | `GetBeachTournamentList` with `<Filter FirstDate LastDate/>`; keep `Type` 4 (World Champs), 51 (Beach Elite), 52 (Challenge), and 3 (Beach World Series) while `COUNT_WORLD_SERIES` is on. 53 (Futures) does not count for LA28. Men's/women's draws are separate tournaments whose `Code` differs by the M/W prefix. | Yes |
| Results per event | `GetBeachTeamList` with `Rank`, `EarnedPointsTeam`, player ids, `FederationCode`, `IsInMainDraw`. A draw counts only when tournament `Status` is 7, or every `IsInMainDraw` team has a rank and points. | Yes |
| Team identity | Pair of player ids (`NoPlayer1`, `NoPlayer2`), sorted. Do NOT key on surnames (Paris data had collisions such as two different Piersma/van Driel teams). | Yes |
| Tournament status | BeachTournamentStatus: 0 NotOpen, 1 Open, 6 Running, 7 Finished, 8 PaymentPending, 9 Paid. Live feeds also use 10 for cancelled events, which is not in that list. Status 8 is common on completed 2023-24 events. | Yes, with those two live-data exceptions |
| Match status | BeachMatchStatus: 1 Scheduled, 2 ReadyToStart, 3 InSet1, 4 Set1Finished, 5 InSet2, 6 Set2Finished, 7 InSet3, 8 Set3Finished, 9 InSet4, 10 Set4Finished, 11 InSet5, 12 Finished, 13 OfficialResult, 14 Corrected, 15 Closed. 3/5/7/9/11 are in a set; 4/6/8/10 are between sets. The docs call 2 ReadyToStart, not a between-sets code. Use `UtcDate`/`UtcTime` for match times (`TimeZone` and `City` are unreliable). | Yes |
| Continental champions (5 per gender) | 2026 continental events (VIS `Type` 7 and others) or a hand-maintained list | No |
| Official ranking (for validation, later) | `<Requests><Request Type="GetBeachOlympicSelectionRanking" ReferenceDate="YYYY-MM-DD" Gender="W" Fields="Position Points Status SelectionRank Rank TeamName TeamCountryCode NbParticipations"/></Requests>` (XML only) | Works for Paris (2024-06-10); empty for LA28 so far |
| World ranking (for context) | `<Request Type="GetBeachRanking" Number="150" Fields="No Date" RankingType="9" Gender="W" EntriesFields="No Rank Name FederationCode Points NbTotalResultsTeam"/>` | Yes |
| Match statistics | `GetBeachStatisticList` with `SumBy="Match"` and `Filter NoTournaments`. Not in the official request list. ItemType 30 is a player; itemType 11 team rows are empty, so team totals are the sum of the two players. An empty string is missing, not zero. A match whose counting fields are all zero was not scouted: those fields are stored blank and `stats_available` is false. Futures (type 53) are not fetched. NbRallies is stored as returned but left out of every metric and plot: the values are not plausible rally counts. | Yes. Identity checks on Spike, Block, Serve, Dig and PointTotal passed on scouted rows. |
| Match weather | Open-Meteo hourly forecast or archive at the coordinates in `la2028/data/venues.csv`. No API key. Modelled WBGT is Liljegren et al. 2008 via thermofeel. | Yes where a court coordinate is stored: Itapema 9582/9583, Finals Doha 7575, Worlds Adelaide 8137, Bhubaneswar 8960, Hamburg 9229. 2027 stops without a published court have no weather. |

## Rules to implement

1. Counting window: events of type 4/51/52 (and type 3 while COUNT_WORLD_SERIES is on) ending on or after 1 Nov 2026 and before the cut-off.
   The 1 Nov 2026 start is inferred from the tie-break text (PDF p4), not stated directly.
2. Eligibility: a team needs at least 8 counting events (PDF p3). That rule is the official one
   (`min_events_mode="strict"`). The race plot stays provisional, ranking teams on points with the
   minimum not applied, until at least 14 teams of that gender (`RANKING_PLACES`, PDF p3) have
   played 8 counting events. Switching when the 8th event finishes would leave few or no teams
   eligible and the plot empty. `on_track_for_min` is events already played plus the most
   non-overlapping counting events this team can still play before the cut-off. Main-draw date
   ranges that intersect count as one (greedy pick by earliest end), and an event already played
   blocks the other half of that pair. A team that can no longer reach 8 is faded. auto (the
   default) switches to strict once 14 teams meet the minimum, and always from the ranking
   cut-off date (`RANKING_CUTOFF`) even if fewer than 14 have. "strict" and "provisional" stay
   explicit overrides.
3. Points: sum of FIVB ranking points earned as a team. Best-N cap: OPEN QUESTION (see below).
4. NOC cap: max 2 teams per NOC across all routes (continental, Worlds, ranking, host).
5. One place per athlete: teams that already won a continental or Worlds place are removed from the
   ranking race; the next team moves up.
6. Host: USA has one guaranteed place per gender; US teams in the ranking compete for a second.
7. Projected cut line: points of the 14th team that would qualify after rules 2-6.
8. Tie-breaks (PDF p4): total points from 1 Nov 2026, then number of events, then best single result,
   second best, etc.

## Plot (one per gender)

Race plot layout as of 12 Dec 2026 is the owner's reference; do not change formatting unless asked.
On 12 Dec 2026 the owner asked for a tighter page, then to stop the 22 pt text colliding. The title is one line, "LA 2028 Race - Women - 12 Dec 2026" (or Men; the date is the as-of day), at 20 pt. Table text, axis tick labels, event labels and tie-marker labels are 18 pt. Nothing else sits above the timeline. The estimate note, and any official-check or FIVB-page note, sit under the table and only when they apply. Tie-marker labels keep the tier or place and the team count only ("T1 x8", "17th x8"); the points stay on the y-axis and the hollow marker plus the note under the table mark an estimate. Those labels sit to the right of the marker. If that would cross the World Series Dubai band they move left of the Itapema line, or onto a light box if that still collides. Event labels stay off the event lines: "Europe (TBC)", "Worlds NL 13-22 Aug 2027", "WS Dubai". Each table column is as wide as its longest entry, so the team, the NOC, the points and the event place do not touch. The ranking uses three blocks when there are more than 30 rows (two if three do not fit), with no "+N more". Columns are #, Team (NOC), Points, then the event column while a focus event exists (dropped when none does). Points is the total the plot uses, with " est." when any of it is estimated, and "—" when it is unknown (never 0). The event header is the event's short name, at most 15 characters: type plus city ("Elite Itapema", "WS Dubai", "Elite J. Pessoa", "Worlds NL"), cut with a trailing "." if longer. The cell is "in" while the team is still playing, otherwise its place, followed by that event's points ("9th · 480", "in · ≥840"; no "est." in this cell), the place alone when the points are unknown, and blank if they did not play. If the blocks do not fit the 2400 px width at 18 pt, the table first widens left of the plot, then drops to one block fewer; text never runs off the figure. Olympic status is a symbol before the team name, in DejaVu Sans: ★ already qualified, ✗ certainly out on the country limit (2 per country, 1 for the USA; grey text), using strictly better ranks. Tied teams of one country are not marked. ★ wins over ✗ and does not count toward the limit. The legend is "★ already qualified · ✗ out on country limit (max 2 per country; USA 1, host place counts as one)". There is no separate USA host place line. The projected cut row sits after the 14th team that takes a ranking place, so skipped ✗, ★ and shared-athlete teams above it add to the rows above the line. A tie that straddles the cut stays above the line, and the drawing-of-lots flag stays. No cut row when no ranking can be formed. The separate Qualified list is left off when every qualified team already has a ★. Outer margins are tight, the gap under the title and between the timeline and the table is small, and the timeline panel is shorter than the table, with the y-axis top just above the highest marker. The x-axis range is unchanged. The figure background is flat #F3E7CF and the axes interior is #FBF6EC. The page uses a generated sand grain, `la2028/site/sand.png`, on the same #F3E7CF, with text #222 and a system sans-serif stack. There is no visible page heading: the tab title and a visually hidden h1 are "LA 2028 Beach Volleyball Olympic Race", and the figure titles carry the name and date. The estimate note and the IOC PDF link stay at the bottom. The figure stays 2400 px wide.

- Cumulative points over time for the top ~20 teams, from 1 Dec 2026 to the cut-off window.
  Until a result changes the total, the line is flat from 1 Dec through the as-of day.
- Event lines from the timeline plot in the background (Beach Elite, World Championships).
- The figure is stacked: the timeline is full width on top and takes most of the
  height. The ranking below is two or three columns, read from the left, each
  filled top to bottom. Columns are #, Team (NOC), Points, and the current event
  while one is in focus. ★ or ✗ sits before the team name. The NOC is in the
  country colour. Every team is listed.
  Width is 2400 px. The table, axis ticks, event labels and tie markers are 18 pt;
  the figure title is 20 pt.
- Line style: solid = projected top 14; dashed and faded = over the NOC cap in the
  projection. The table ✗ is the country-limit mark (grey text), including teams below
  the cut. A ★ before the name is a team already qualified by another route; faded = under
  8 events in strict mode, or unable to reach 8 before the cut-off in provisional mode.
  The cut line is dashed. While the 8-event minimum cannot yet apply it is labelled a
  provisional cut, and nobody is called qualified by the ranking.
- Plot labels use the VIS team Name, split on "/". Each part is one player, in order, with
  whitespace collapsed. Player first and last names are used only to replace a part that is
  empty or garbled, and to grow a label when two different players would otherwise match.
  Garbled means initials stand in for the name ("Yan  X./X. Y. Xia"). A normal "Surname I."
  keeps the initial without a period ("Mol H"). Longer than seven characters: the first six
  and a dot. A cut that ends on a space, hyphen or apostrophe drops that character first
  ("Marie-Sara" is "Marie.").
  Every box and line on a plot uses the same label.
- Colour: one per country, from `la2028/data/flag_colors.csv` (`precision` is
  `official` or `approximation`), stored in `la2028/data/country_colors.csv`.
  Distance is CIE76. Countries with one usable colour are fixed. The choice
  minimises pairs closer than 10, then the sum of how far those pairs fall
  short of 10, then maximises the smallest distance. A stored colour is kept;
  only a new country is assigned.
  `python la2028/update.py --reassign-colors` is the only run that recolours a
  country already in the file. White and any colour below contrast 3:1 on white
  (WCAG 2.1 non-text) is left out. Two teams from one country share the colour
  and take different line styles.   The timeline shows a rank number, not a name.
  Names are in the table below it.
- Both this plot and the timeline mark the calendar as published through the last counting event
  (`ranking.last_published_counting_end`). A later non-counting event, such as the U21 world
  championships on 31 Oct 2027 (VIS type 13), does not move that date.
- Projected cut line computed from the rules, not hard-coded.
- Optional second panel: points per event (bar chart), as in the commented code in `road2paris.ipynb`.

## Open questions (defaults in brackets)

1. Best-N cap on results? The LA28 PDF does not say. Paris used best 12. [configurable, default 12;
   validate against FIVB's ranking once published]
2. Continental champions: from VIS or a hand-written list? [hand-written CSV `la2028/data/continental_champions.csv`]
3. Live projection during an event from the bracket? [yes. A known format gives
   each team a floor (lose every match still left) and a ceiling (best place still
   open; 1 while a main-draw team can win the event, and 1 for a qualification team
   only while it can still reach the main draw). A finished team has floor = ceiling
   = its place. Points for those places are filled only when that format's table is
   verified. beach_elite_2026_v1 is unverified, so the places are filled and the
   points stay blank in the stored estimates. The race plot still draws a decided
   place at that table's team points, on the event's main-draw end date. A team
   still in is drawn at its floor ("≥480 est." for an Itapema 9th) and ranked with
   teams on the same points. Teams tied at the same points and date are
   one marker ("17th x8 - 390 est."). A team on their own line is marked with a
   rank number. While the table is unverified the marker is
   hollow and the table points end in "est." Those points are not official and
   are not used in the ranking. An unknown
   structure still records a place for teams already
   out, with no floor or ceiling. Official rank and points replace the estimate
   when the draw is final.]
4. Does the Beach World Series (VIS type 3) count? The LA28 PDF (p3-4) names only the
   World Championships and Beach Pro Tour Elite and Challenge. VIS lists Beach World
   Series Dubai, 20-24 Jan 2027 (tournaments 9584 men / 9585 women), as type 3.
   Checked 11 Dec 2026: no 2027 Elite or Challenge event is filed as type 3; those
   stays are still type 51, and the published 2027 calendar has no Challenge events.
   [COUNT_WORLD_SERIES, default True, so Dubai counts until FIVB says otherwise]
5. Outdoor WBGT. [thermofeel 2.3.0 `calculate_wbgt_liljegren`, Liljegren et al. 2008.
   Open-Meteo's `wet_bulb_temperature_2m` stays the psychrometric wet bulb. The natural
   wet bulb and globe come from thermofeel. 10 m wind is scaled to about 2 m inside
   thermofeel: default `WIND_SCALING="liljegren"` (stability-dependent power law).
   `"brode"` is the log profile with roughness length 0.01 m. Solar zenith uses the
   NOAA calculator equations because thermofeel has no solar-position helper. A missing
   input stays blank.]

## Beach Elite 2026 points (Itapema regulations)

Format `beach_elite_2026_v1` in `la2028/estimates.py`, from the Beach Elite Itapema 2026
Specific Competition Regulations, "-28 DAYS" version, p.9:
https://images.volleyballworld.com/image/upload/fl_attachment/fivb-prd/l6ipnb4y3zr1awkk2g17.pdf
The PDF is not in the repo. A local copy belongs only in `.cache/docs/`.

Per athlete: 1:600, 2:510, 3:465, 4:420, 5:330, 9:240, 17:195, 25:150, 33:128.
Team points are double that. 17th is the round-of-24 losers, 25th is pool 4th,
33rd is the qualification-tournament losers (team points 390, 300 and 256).

Status stays `unverified`, so the table is not used for estimates. The check
skips until both 9582 and 9583 are tournament status 7 or 8 and every main-draw
and qualification team has `EarnedPointsTeam`. Once that is true it compares
places 1, 2, 3, 4, 5, 9, 17, 25 and 33. A difference fails the test and names
the place, the expected team points, the VIS team points and the team names.
VIS is what counts and the format stays unused. A later commit sets the status
to `verified`, and only after that check has seen every place match in both draws.

## Match weather

Hourly Open-Meteo data is joined to each match's `UtcDate`/`UtcTime` at the court in
`la2028/data/venues.csv`. A row without coordinates is left blank rather than guessed.
The values are gridded model output (a few kilometres), not a sensor on the court, and
beach wind can differ from the grid. Stored fields are air temperature, psychrometric
wet bulb (`wet_bulb_temperature_2m`), humidity, wind, radiation, surface pressure, and
modelled WBGT (`wbgt`, labelled "modelled WBGT (Liljegren 2008, via thermofeel)") with
`natural_wet_bulb_c` and `globe_c`. `wbgt_status` is `computed` or the reason it was not
(for example `missing input`). `la2028/plot_weather.py` draws a timeline per event and an
exploratory comparison of serve faults and attack efficiency against wind and WBGT.
Those scatters are small samples, not a result. The archive starts with Itapema
(9582 men, 9583 women), once both draws are finished. Doha Finals 7575, Adelaide
Worlds 8137, Bhubaneswar 8960 and Hamburg 2026 9229 started before 1 Dec 2026
and were men only, so they are not stored.
Dubai, João Pessoa, Saquarema, Ostrava, Hamburg 2027 and the 2027 World Championships
have no single published court coordinate, and the two Europe stops are still TBA, so
those rows stay blank. Licence: CC BY 4.0. Attribution: Weather data by Open-Meteo.com
(https://open-meteo.com/).

## Analytics archive

Finished events are stored once under `la2028/data/archive/<tournament_no>/` on the `data` branch and then left alone. `main` does not hold those files. A later VIS change is written under `revisions/<date>/` and reported; the original is not modified. A draw that is not frozen yet is read from VIS. A running event goes to `la2028/output/live/` (not committed). Each run rebuilds `la2028/output/olympic_run.sqlite` from the frozen files plus the live folder. Missing cells stay blank, never zero. The SQLite file is not committed; it is inside the daily artifact.

The archive keeps counted events (Worlds, Beach Elite, Challenge, and World Series while `COUNT_WORLD_SERIES` is on) whose main draw starts on or after 1 Dec 2026, both genders. Each draw is frozen on its own once it is final. Itapema (9582 men, 9583 women) is the first. An event that starts before that date is never stored. Futures (type 53) are not stored. Doha Finals 7575, Adelaide Worlds 8137, Bhubaneswar 8960 and Hamburg 2026 9229 can be rebuilt from VIS if they are needed; they are not in this archive.

A draw is final when VIS status is 7 (Finished), 8 (PaymentPending), or 9 (Paid) and every main-draw team has `EarnedPointsTeam`. Status 9 is the state after PaymentPending. Itapema stays unfrozen until each draw reaches that.

`teams.csv` has `entry_status`: `main_draw` (`IsInMainDraw`), `qualification` (`IsInQualification` and not the main draw), `reserve` (`IsInReserve`, or neither draw flag), `withdrawn` (`Status` 1 Deleted, 2 Withdrawn, or 3 WithdrawnWithMedicalCert). `final_place` is blank for reserve and withdrawn.

`la2028/data/archive/manifest.csv` records the freeze date, row counts, source, and a sha256 of each file. `archive.verify()` checks the files still match. Tables, units, time zones, and the example win-rate query are in `la2028/data/archive/README.md`. Weather data by Open-Meteo.com (CC BY 4.0).

The calendar is one generated file, `la2028/output/calendar.csv`. Dated calendar copies are not committed.

## Deployment (live since 12 Dec 2026)

The plots are published on GitHub Pages: https://ikarosilva.github.io/olympic_run/
The repo is public (free plan; Pages needs that). Pages source is "GitHub Actions".
Pull requests and issues are turned off in the repo settings. This checkout does not
change repo settings or visibility.

### Build-only workflow

`.github/workflows/update.yml` rebuilds the LA28 outputs and uploads them as a
downloadable artifact. It does not push commits and does not need a secret.
The `update` job does not publish. A separate `deploy` job, which needs
`update` and runs only on `main`, publishes `la2028/output/site/` (the page,
the three PNGs, and `sand.png`). The CSVs, the SQLite file, and the archive
are not published.

- Triggers: a push to `main` (markdown-only pushes are ignored), the daily
  schedule, and a manual run. Pull requests do not run this workflow.
  Pull requests are disabled in the repo settings.
- Schedule: 06:17 UTC every day (`17 6 * * *`). Off-peak, and not at minute 0.
  Scheduled runs use the default branch, which is `main`.
- Manual run: Actions tab -> "LA28 update" -> Run workflow. Pick branch `main`.
  A newer push cancels a run that is still going.
- What a run does: check out that branch, install `requirements.txt` then
  `requirements-dev.txt` with `pip install --require-hashes`, run `pip-audit`
  on `requirements.txt`, run `pytest la2028/tests`, run `python la2028/update.py`,
  then `python la2028/check_official.py`, and upload `la2028/output/` as
  `la28-output-<YYYY-MM-DD>` kept for 14 days. The upload fails if that directory
  is empty. The artifact name keeps the UTC date. The files inside it do not.
- Output files have fixed names and are overwritten each run. They are not
  committed (`la2028/output/` is gitignored except `validate_paris.md`). Each
  figure says "as of 12 Dec 2026" (UTC). Each CSV has an `as_of` column.
  Names: `race_men.png`, `race_women.png`, `timeline.png`, `estimates.csv`,
  `calendar.csv`, `projections.csv`, `official_check.csv`,
  `team_stats_event.png`, `team_stats_season.png`, `weather_explore.png`,
  `weather_timeline_<tournament no>.png`.
- The check reads VIS `GetBeachOlympicSelectionRanking`. While that list is empty
  it prints "official ranking not published yet" and the race subtitle stays blank
  apart from the as-of line. When a list exists it writes `official_check.csv`.
  Rank or points differences are reported and do not fail the run.
- The same run also reads the ranking description on the FIVB Olympic ranking pages
  (women and men; one request each, no retries). Only the `data-heading` text that
  starts "The Olympic Ranking is established based on..." is kept. The ranking table
  is not parsed. The stored copy is `la2028/data/fivb_olympic_page_baseline.json`
  (url, text, date checked). If that text changes, or it no longer mentions 2023,
  the run prints "FIVB Olympic ranking page changed: check the official LA28 list",
  adds that line to `official_check.csv`, and adds "FIVB page changed - check" to
  the race-plot subtitle. A failed fetch or a missing description prints
  "FIVB page not checked: ..." and the run continues. The script never rewrites the
  baseline. To accept a new description, edit that JSON by hand (replace `text` and
  `checked`) and commit it.
- Python is 3.12, the version named in the lock files. Runner is `ubuntu-latest`.
- VIS responses are cached in `la2028/data/cache/` between runs and saved again
  at the end of each run. One run per day. No retry loop. A missing event stays
  missing. A failure of the whole calendar request, the audit, or the tests
  fails the run.
- Permissions: `contents: read` on the workflow. `pages: write` and
  `id-token: write` are set only on the `deploy` job, which uses the
  `github-pages` environment.

What to look for in the first manual run: the audit and pytest steps are green,
`python la2028/update.py` exits 0, and the run's Artifacts section has
`la28-output-<date>` containing the race plots, the timeline, and the estimates
CSV. A red audit step means `pip-audit` found a vulnerability. A red update step
means VIS or the plot failed for a reason other than one missing event.

Owner-only settings to check (not changed from here):

- Settings -> Actions -> General -> Workflow permissions: "Read repository contents".
- Settings -> Actions -> General -> Fork pull request workflows: "Require approval for all external contributors".
- Settings -> Collaborators: nobody but the owner.
- Settings -> GitHub Apps: only the apps in use.

Branch protection and Pages on a private repo need GitHub Pro. Neither is turned on.

Facts to keep in mind:
- A Pages site is public to anyone with the link, even when built from a private
  repo (only GitHub Enterprise can restrict access). Turning Pages on = plots public.
- Pages from a private repo needs a paid GitHub plan; on the free plan the repo
  itself must be public.
- Scheduled workflows run in UTC and can start late when GitHub is busy (fine for daily).
- Private repos have a monthly Actions-minutes allowance; a 1-2 minute daily run should fit.
- In public repos, GitHub disables scheduled workflows after 60 days without repo
  activity (check the current GitHub docs on whether workflow runs count).
- Use the "GitHub Actions" Pages source (upload the built site as an artifact), so
  generated images are not committed every day.

Steps:
- [x] Open ranking work (overlap-aware on-track count, auto-mode switch).
- [x] `update.py` writes `la2028/output/site/` from `la2028/site/index.html`
      (gitignored with the rest of `output/`). The page is `index.html`,
      `race_women.png`, `race_men.png`, and `timeline.png`. Plain HTML and inline
      CSS, no JavaScript, no external fonts, scripts, or trackers. The figure
      titles carry the date. The page has no visible heading. It says points
      marked "est." are unofficial estimates and that this is not an official
      FIVB/IOC ranking, and links the IOC qualification PDF.
      No weather figure is on the page, so the Open-Meteo line is omitted.
- [x] Preview the page locally: `la2028/output/site/` after `python la2028/update.py`.
- [x] The `deploy` job in `.github/workflows/update.yml` publishes that directory
      on `main` with GitHub-owned actions pinned to commit SHAs. Triggers are a
      push to `main` (ignoring markdown), the daily schedule, and
      `workflow_dispatch`. There is no pull request trigger. The existing
      artifact of the full output directory is unchanged.
- [x] Repo made public (12 Dec 2026). Instead of a fresh single commit, the IOC PDF
      was removed from all history with git-filter-repo; the owner kept the author email.
- [x] Pages on (source: GitHub Actions); first deploy succeeded on 12 Dec 2026.
- Sending the link to the audience is in the TODO list at the top.

## References

Official FIVB VIS documentation (field names, enums; where it disagrees with live data, trust live data):
- Request list: https://www.fivb.org/VisSDK/VisWebService/
- Data model and enums: https://www.fivb.org/VisSDK/Fivb.Vis.Model/

Open-Meteo (hourly forecast and historical archive; no API key):
- Forecast variables: https://open-meteo.com/en/docs
- Licence (CC BY 4.0; attribute "Weather data by Open-Meteo.com"): https://open-meteo.com/en/licence
  Every stored weather table carries that line.
- Hourly names used: `temperature_2m`, `relative_humidity_2m`, `dew_point_2m`, `wind_speed_10m`, `wind_gusts_10m`, `wind_direction_10m`, `shortwave_radiation`, `direct_radiation`, `diffuse_radiation`, `cloud_cover`, `wet_bulb_temperature_2m`, `surface_pressure`. There is no WBGT variable.

WBGT model:
- Liljegren, J. C., Carhart, R. A., Lawday, P., Tschopp, S., and Sharp, R. (2008). Modeling the wet bulb globe temperature using standard meteorological measurements. Journal of Occupational and Environmental Hygiene, 5(10), 645-655. https://doi.org/10.1080/15459620802310770
- thermofeel 2.3.0 (ECMWF, Apache-2.0), `calculate_wbgt_liljegren`: https://github.com/ecmwf/thermofeel
- 10 m to 2 m wind: the same function's `wind_scaling="liljegren"` (default here) or `"brode"` (log profile, roughness length 0.01 m; Bröde et al. 2012, https://doi.org/10.1007/s00484-011-0454-1).
- Solar zenith: NOAA solar calculator equations, https://gml.noaa.gov/grad/solcalc/solareqns.PDF . Checked against the NREL SPA example in Reda and Andreas (2004).

`GetBeachStatisticList` is not on the official VIS request list. Field names were checked against live Itapema data. A description of the request is in MaciejRud/beach-volley-live `docs/PLAN-STATYSTYKI.md` (Polish, reference only; do not copy that code).

Other GitHub projects using VIS (reference only; do not copy code):
| Repo | What | Licence | Use |
|---|---|---|---|
| [MaciejRud/beach-volley-live](https://github.com/MaciejRud/beach-volley-live) | Next.js live-score app on VIS; `docs/FIVB-API-Documentation.md` and `LEARNINGS.md` document status codes, team fields (`IsInMainDraw`), UTC times and pitfalls | none (all rights reserved) | Read for API knowledge, e.g. live match detection |
| [claromes/fivbvis](https://github.com/claromes/fivbvis) | Python VIS client (PyPI `fivbvis`), 11 beach requests, raw XML | GPL-3.0 | Reference; we keep our own `vis.py` |
| [openvolley/fivbvis](https://github.com/openvolley/fivbvis) | R VIS client with caching | MIT | Reference |
| [BigTimeStats/beach-volleyball](https://github.com/BigTimeStats/beach-volleyball) | AVP + FIVB match archive with match stats (kills, errors, hitting %) for about 20 FIVB events; data to Jan 2022 | none stated | Possible historical team stats later |

## Dependencies

Three lock files, each generated with `pip-compile --generate-hashes` from the matching `.in` file. Install with `pip install --require-hashes -r <file>`.

| File | Who uses it |
|---|---|
| `requirements.txt` | LA28 pipeline (pandas, numpy, matplotlib, requests, thermofeel 2.3.0) |
| `requirements-notebook.txt` | Paris notebook only (adds seaborn and Jupyter) |
| `requirements-dev.txt` | Tests and audits (adds pytest, pip-tools, pip-audit) |

Update routine: monthly, or when an alert arrives, run `pip-compile --upgrade --generate-hashes` on each `.in` file, then `pip-audit` on all three lock files with the default PyPI service and with `-s osv`. Tests must pass before the new locks are committed. thermofeel stays at 2.3.0 until that pin in `requirements.in` is changed on purpose.

No Dependabot or other dependency bots (owner decision). Updates follow the routine above.

## Housekeeping rules

- Never commit anything under `.cache/` or `la2028/data/cache/`, and never commit the IOC PDF or any other copyrighted document. Link to it instead.
- No absolute personal paths (e.g. `/home/<user>/...`, `/Users/<user>/...`), usernames, email addresses, hostnames or IP addresses in files. Use generic placeholders.
- No secrets in code or config. If a key is ever needed, it goes in an environment variable or a gitignored `.env` file, never in the repo.
- Before each commit, check the staged diff for these items.
- New or upgraded dependencies only after approval, always pinned with hashes, and `pip-audit` must be clean.

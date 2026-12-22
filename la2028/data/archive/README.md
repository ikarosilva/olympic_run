# Event archive

These files live on the `data` branch, not on `main`. The freeze job writes them. Nobody edits that branch by hand.

A counted event (Worlds, Beach Elite, Challenge, and World Series while `COUNT_WORLD_SERIES` is on) is stored once its main draw has started on or after 1 Dec 2026 and the draw is final: VIS status 7, 8 or 9, and every main-draw team has `EarnedPointsTeam`. Men and women are separate tournaments and are frozen on their own. Futures are not stored. A draw that is not final yet is skipped and tried again on the next run.

Files already frozen are never modified or deleted. If a later VIS response differs, the new bytes go under `<tournament_no>/revisions/<YYYY-MM-DD>/` with their own `manifest.csv`. The original folder stays. The job summary lists the files, how many rows changed, and the old and new points for each team. If nothing differs, nothing is written.

`manifest.csv` in this directory records when each folder was first frozen, how many rows each table has, the source, and the sha256 of the file. A test checks that the files still match those hashes. A revision manifest is only about that dated copy.

Itapema (9582 men, 9583 women) is the first stop. Doha Finals 7575, Adelaide Worlds 8137, Bhubaneswar 8960 and Hamburg 2026 9229 started before 1 Dec 2026 and were men only, so they are not in this archive. Those four can be rebuilt from VIS if they are ever needed.

A running event is written to `la2028/output/live/<tournament_no>/` with the same tables. That folder is not committed. Each run builds `la2028/output/olympic_run.sqlite` from this archive plus the live folder (same table names). The SQLite file is not committed. It is included in the daily artifact.

An event is written here only when VIS status is 7 (Finished), 8 (PaymentPending), or 9 (Paid) and every main-draw team has `EarnedPointsTeam`. Status 9 is the state after PaymentPending. Missing values are blank. A blank is not a zero. Birth dates, emails and phone numbers are refused and are not stored.

CSV rows are sorted. Column order is fixed. Times inside these files are UTC. There is no fetch timestamp.

Weather data by Open-Meteo.com (CC BY 4.0, https://open-meteo.com/).

## tournament.csv

One row. Source: VIS tournament list, plus the court from `la2028/data/venues.csv`.

| Column | Unit | Meaning |
|---|---|---|
| tournament_no | VIS number | |
| name | | VIS name |
| type | VIS type code | 51 Elite, 52 Challenge, 54 Finals. Futures (53) are not stored |
| gender | | `M` or `W` |
| venue | | Court name from `venues.csv` |
| city | | |
| country | | Venue country, or the VIS country code when the venue has none |
| federation_code | | Host federation code from VIS (`BRA`), the same code system as `teams.noc`. Used for the home flags |
| lat | degrees, WGS84 | Court latitude |
| lon | degrees, WGS84 | Court longitude |
| start_date | calendar date | Main-draw start, as published by VIS. No clock |
| end_date | calendar date | Main-draw end, as published by VIS. No clock |
| status | VIS status | 7, 8, or 9 |
| points_table | | Blank unless an estimate table applies. Itapema uses `beach_elite_2026_v1` |
| points_status | | Blank, or `unverified` while that table is not confirmed by official VIS points |

## teams.csv

One row per team that has both player ids. Source: VIS `GetBeachTeamList`.

| Column | Unit | Meaning |
|---|---|---|
| tournament_no | | |
| team_key | | Sorted player-id pair, `lower-higher` |
| player1_id | VIS player number | Lower id |
| player2_id | VIS player number | Higher id |
| team_name | | |
| noc | | Federation code as VIS published it |
| entry_status | | `main_draw` when `IsInMainDraw` is set, including a qualifier who reached the main draw. `qualification` when `IsInQualification` is set and the team is not in the main draw. `reserve` when `IsInReserve` is set, or neither draw flag is set. `withdrawn` when `Status` is 1 (Deleted), 2 (Withdrawn), or 3 (WithdrawnWithMedicalCert) |
| seed | | Blank. The stored team request does not include a seed |
| final_place | place | VIS rank. Blank when missing, and always blank for `reserve` and `withdrawn`. A rank of 0 is stored as blank |
| vis_points | team points | Official `EarnedPointsTeam` when it is a positive integer. Blank until then. Zero is not treated as official |
| est_points | team points | Estimate when `vis_points` is blank and a points table applies. Otherwise blank |
| est_status | | `unverified` when `est_points` is filled from the Beach Elite table. Otherwise blank |
| entry_position | place | Position in the entry list (VIS `PositionInEntry`). Pre-event strength; VIS leaves `MainDrawSeed` blank |
| entry_points | team points | Entry points (VIS `EntryPoints`), the team's ranking points when it entered. Pre-event strength |
| player1_height_cm, player2_height_cm | cm | VIS player height (published in micrometres, stored as whole cm). Outside 140–230 cm is blank. Many players have no height in VIS |
| team_height_cm | cm | Mean of both players, one decimal. Blank unless both heights are known |
| player1_age, player2_age | years | Whole years on the main-draw start date, computed from the VIS birth date. The birth date itself is never stored |
| team_age | years | Mean of both players, one decimal. Blank unless both ages are known |

## matches.csv

One row per match. Source: VIS `GetBeachMatchList`.

| Column | Unit | Meaning |
|---|---|---|
| tournament_no | | |
| match_no | VIS match number | |
| round | | VIS round name |
| phase | | VIS round phase |
| team_a_key | | Same key as `teams.team_key` |
| team_b_key | | |
| winner_key | | VIS winner when present. Otherwise the side with more sets on a closed match. Blank when the match is not closed or the sets are level |
| sets_a | sets won | VIS match points. Rally-by-rally lines are not in the stored fields |
| sets_b | sets won | |
| start_time_utc | UTC | `YYYY-MM-DDTHH:MM:SSZ` from VIS `UtcDate` and `UtcTime` |
| start_time_local | | Venue clock, `YYYY-MM-DDTHH:MM:SS` with no zone (VIS LocalDate/LocalTime). Blank when VIS has none |
| court | | VIS court |
| duration_min | minutes | Sum of the played sets' durations, rounded (VIS has no match-duration field). Blank when any played set has no duration |
| city | | Tournament city (same as `tournament.city`; every match of an event has the same value) |
| country | | Tournament country (same as `tournament.country`) |
| set1_a … set3_b | points | Points per set for team A and team B (VIS `PointsTeamASet1` …). Blank for a set not played |
| set1_duration_s … set3_duration_s | seconds | Set duration as published by VIS. Blank when not published |
| home_a, home_b | True/False | The team plays in its own country: `teams.noc` equals `tournament.federation_code`. Blank when either is unknown |

## match_team_stats.csv and match_player_stats.csv

Source: VIS `GetBeachStatisticList`. Keyed by `tournament_no`, `match_no`, and `team_key`. The player table also has `player_id`.

`stats_available` is `True` or `False`. An all-zero scout is missing, so the counting fields are blank and `stats_available` is `False`. A blank cell is not a zero. Counts are integers (actions, or rallies/matches/sets for the `nb*` fields).

Counting columns, same order in both tables: `spikeTotal`, `spikePoint`, `spikeFault`, `spikeContinue`, `blockTotal`, `blockPoint`, `blockFault`, `blockContinue`, `serveTotal`, `servePoint`, `serveFault`, `serveContinue`, `receptionTotal`, `receptionFault`, `receptionContinue`, `digTotal`, `digExcellent`, `digFault`, `digContinue`, `setTotal`, `setFault`, `setContinue`, `pointTotal`, `attemptTotal`, `faultTotal`, `nbRallies`, `nbMatches`, `nbSets`.

Team rows are the sum of the two players when both were scouted. So in a team row `nbMatches` is 2 and `nbSets` is twice the sets played; use a player row for match size. `nbRallies` is not a usable rally count (about 470 per player in a 96-rally match; its meaning is unknown).

## weather_hourly.csv

One row per hour from the first match day through the last, at the court coordinate. Source: Open-Meteo historical archive. WBGT is computed here (Liljegren 2008, via thermofeel); it is not an Open-Meteo variable. Wind height is the Open-Meteo 10 m wind. The psychrometric wet bulb is Open-Meteo's `wet_bulb_temperature_2m`, not the Liljegren natural wet bulb.

| Column | Unit | Meaning |
|---|---|---|
| tournament_no | | |
| time_utc | UTC hour | `YYYY-MM-DDTHH:MM:SSZ` |
| temperature_c | °C | Air temperature, 2 m |
| relative_humidity_pct | % | Relative humidity, 2 m |
| wind_speed_ms | m/s | Wind speed |
| wind_height_m | m | 10 |
| shortwave_radiation_w_m2 | W/m² | Shortwave radiation |
| wet_bulb_c | °C | Psychrometric wet bulb, 2 m |
| wbgt_c | °C | Modelled WBGT |
| wbgt_status | | `computed`, or the reason it was not (for example `missing input`) |

## match_weather.csv

Weather at the match start, using the nearest UTC hour, plus the mean over the match when `duration_min` is known. The mean covers hours from the start hour up to, but not including, the hour after the match ends. When the duration is blank, the `*_mean` columns are blank.

Columns: `tournament_no`, `match_no`, then the same weather columns as `weather_hourly.csv` (`time_utc` is the chosen hour), then `duration_min`, `temperature_c_mean`, `relative_humidity_pct_mean`, `wind_speed_ms_mean`, `wet_bulb_c_mean`, `wbgt_c_mean`. Units match the hourly table. Means use the same precision as the hourly values.

## manifest.csv

| Column | Meaning |
|---|---|
| tournament_no | |
| frozen_date | Calendar date the folder was first written. Not a fetch time |
| source | `VIS`, or `VIS, Open-Meteo` when the folder has weather rows |
| `<table>_rows` | Data rows, not counting the header |
| `<table>_sha256` | SHA-256 of the file bytes |

## SQLite

`la2028/output/olympic_run.sqlite` is rebuilt every run and then deleted and written again, so it has no leftover rows. Blank CSV cells become NULL. Integer and decimal strings become numbers. `team_key` stays text. A live tournament is omitted when that number is already frozen. Indexes: `tournament_no`, `match_no`, `team_key` (and `team_a_key`, `team_b_key`, `winner_key`, `player_id` where that column exists).

Win rate by team and temperature band, using the temperature at the start hour. A team is the winner when `winner_key` matches. Bands are under 20 °C, 20–25, 25–30, and 30 or above.

```sql
WITH sides AS (
    SELECT team_a_key AS team_key, winner_key, match_no, tournament_no FROM matches
    UNION ALL
    SELECT team_b_key, winner_key, match_no, tournament_no FROM matches
)
SELECT
    s.team_key,
    CASE
        WHEN w.temperature_c < 20 THEN '<20'
        WHEN w.temperature_c < 25 THEN '20-25'
        WHEN w.temperature_c < 30 THEN '25-30'
        ELSE '>=30'
    END AS temperature_band_c,
    AVG(CASE WHEN s.winner_key = s.team_key THEN 1.0 ELSE 0.0 END) AS win_rate,
    COUNT(*) AS matches
FROM sides s
JOIN match_weather w
  ON w.tournament_no = s.tournament_no AND w.match_no = s.match_no
JOIN teams t
  ON t.tournament_no = s.tournament_no AND t.team_key = s.team_key
WHERE w.temperature_c IS NOT NULL
  AND s.winner_key IS NOT NULL
  AND t.entry_status IN ('main_draw', 'qualification')
GROUP BY s.team_key, temperature_band_c
ORDER BY s.team_key, temperature_band_c;
```

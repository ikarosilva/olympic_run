# olympic_run

Beach volleyball **Olympic ranking race** analysis for Paris 2024 (FIVB points race).

## Contents

- `Paris2024.csv` — team ranking snapshots (player names, country, points, date, gender)
- `road2paris.ipynb` — rank trajectories and elite-point reference plots (men / women)

## Run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
jupyter notebook road2paris.ipynb
```

## Notes

Data is public ranking information. Notebook path expects `Paris2024.csv` in this directory.

## LA 2028 (branch `LA2028`)

Olympic ranking race for LA28. Results come live from the FIVB VIS web service
(`www.fivb.org/Vis2009/XmlRequest.asmx`, the source behind fivb.com rankings; public but undocumented).
Responses are cached under `la2028/data/cache/` (gitignored). Finished tournaments stay cached;
unfinished ones are refetched after a few minutes.

- Official qualification system (IOC/FIVB, version 10 July 2026): https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/VBV-LA28-Qualification-System.pdf
  Not stored in the repo (IOC copyright). Place your own copy at `.cache/docs/VBV-LA28-Qualification-System.pdf` (that folder is gitignored). Do not commit the PDF.
- `la2028/rules.py`: places, NOC cap, dates, and the best-N setting (default 12; the PDF does not say)
- `la2028/vis.py`: VIS client
- `la2028/ranking.py`: our own Olympic Ranking from event results (FIVB has not published one for LA28)
- `la2028/data/continental_champions.csv`: 2026 continental winners verified from VIS and the linked reports
- `la2028/plot_timeline.py`: timeline from today to the Games
- `la2028/plot_race.py`: ranking race, one figure per gender. Each run also appends `la2028/output/projections.csv` (one snapshot per day)
- `la2028/update.py`: refresh VIS, rebuild the timeline and both race plots, append the projection history, and refresh match stats and weather for events that have started
- `la2028/validate_paris.py`: compare a Paris-rules run with FIVB's published 10 Jun 2024 ranking
- `la2028/plot_team_stats.py`: attack efficiency and serve errors for one event, and season means against event points. NbRallies is not plotted. Not part of the race plot.
- `la2028/data/stats/<tournament>/`: player and team match stats (GetBeachStatisticList). An all-zero scout row is missing (`stats_available` false), not a real zero. Futures (type 53) are not stored.
- `la2028/data/venues.csv` and `la2028/data/weather/`: court locations and Open-Meteo hourly values for events with a published court. WBGT is not computed. Weather data by Open-Meteo.com (CC BY 4.0, https://open-meteo.com/)

```bash
python la2028/update.py                   # timeline, both race plots, projections.csv
python la2028/plot_timeline.py            # la2028/output/timeline_<date>.png
python la2028/plot_race.py                # la2028/output/race_men_<date>.png and race_women_<date>.png
python la2028/plot_race.py --today 2026-12-11 --best-n 12 --cutoff 2028-02-29
python la2028/plot_team_stats.py          # team_stats_event_<date>.png and team_stats_season_<date>.png
pytest la2028/tests
```

A daily refresh, not installed here. The cache already refuses to ask VIS more than once every 5 minutes; once a day is enough. Change the path to this checkout:

```
0 7 * * * cd /path/to/olympic_run && .venv/bin/python la2028/update.py
```

Per gender, 24 teams: 5 continental champions (2026), 1 world champion (2027),
14 from the Olympic Ranking (cut-off somewhere in 29 Feb–31 Mar 2028, TBC), 3 Olympic Q-Series winners (May–June 2028), 1 host.
The race plot's cut line is the points of the last team those rules would qualify. A team needs 8 counting
events before a ranking place (PDF p3). That strict rule is the official one. The plot stays provisional
(ranked on points only, dashed cut, title says so) until at least 14 teams of that gender have played 8
counting events, or until the ranking cut-off (29 Feb 2028 in the current setting), whichever comes first. On the calendar published on 11 Dec 2026 a team can play at most 8 of the 9 counting
events through the World Championships: the May Europe stop and Ostrava both end 30 May 2027, so they
count as one. Strict mode therefore cannot apply before that calendar ends, and only once 14 teams have
actually played 8. Teams that can no longer reach 8 events before the cut-off are faded. Until a counting
event has finished (the first is Beach Elite Itapema, 10–13 Dec 2026) the figures have no team lines.

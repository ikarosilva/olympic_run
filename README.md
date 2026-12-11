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

Work in progress for the LA28 Olympic race. Data comes live from the FIVB VIS web service
(`www.fivb.org/Vis2009/XmlRequest.asmx`, the source behind fivb.com rankings; public but undocumented).

- `la2028/docs/VBV-LA28-Qualification-System.pdf`: official qualification system (version 10 July 2026)
- `la2028/rules.py`: rule constants taken from that PDF (places, NOC cap, key dates)
- `la2028/vis.py`: minimal VIS client
- `la2028/plot_timeline.py`: timeline from today to the Games with Beach Elite, World Championships,
  ranking cut-off window, Olympic Q-Series and the Games

```bash
python la2028/plot_timeline.py            # writes la2028/data/calendar_<date>.csv and la2028/output/timeline_<date>.png
```

Key format changes vs Paris 2024 (per gender, 24 teams): 5 continental champions (2026), 1 world champion (2027),
14 from the Olympic Ranking (cut-off 29 Feb - 31 Mar 2028, TBC), 3 Olympic Q-Series winners (May-June 2028), 1 host.

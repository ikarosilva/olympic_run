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

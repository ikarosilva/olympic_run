# Prompt for a coding agent

Copy everything below the line into the agent.

---

You are working in the `olympic_run` repo on branch `LA2028`. Read these first:

- `la2028/PLAN.md`: the plan, verified FIVB VIS API requests, rules to implement, open questions with defaults.
- Official LA28 beach volleyball qualification rules: https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/VBV-LA28-Qualification-System.pdf (local copy, not in git: `.cache/docs/VBV-LA28-Qualification-System.pdf`).
- `la2028/rules.py`, `la2028/vis.py`, `la2028/plot_timeline.py`: existing code; reuse and extend it.
- `road2paris.ipynb`: the Paris 2024 version of the ranking-race plot, for visual style only.

## Task

Build the LA28 Olympic Ranking race plot, one per gender (men, women).

1. `la2028/vis.py`: add `team_results(tournament_no)` using `GetBeachTeamList` (see PLAN.md) and a
   simple on-disk JSON cache under `la2028/data/cache/` keyed by request. Finished tournaments can be
   cached permanently; unfinished ones must be refetched.
2. `la2028/ranking.py`: build a results table (one row per team per counting event: date, tournament,
   team key from sorted player ids, team name, NOC, rank, points). Compute the ranking as of any date,
   applying the rules in PLAN.md section "Rules to implement": counting window, 8-event minimum,
   best-N cap (setting in `rules.py`, default 12), NOC cap of 2, one place per athlete, host USA,
   tie-breaks. Output the projected 14 qualifiers and the cut line.
3. `la2028/data/continental_champions.csv`: columns `gender,confederation,event,player1,player2,noc`.
   Leave it with a header and a comment row if you cannot find the winners; do not invent them.
4. `la2028/plot_race.py`: one figure per gender as described in PLAN.md section "Plot". Save to
   `la2028/output/race_<gender>_<date>.png`. CLI like `plot_timeline.py` (`--today`).
5. Tests in `la2028/tests/` with pytest, using small hand-made fixtures (no network): NOC cap, one place
   per athlete, 8-event minimum, best-N cap, tie-breaks, team key ignores player order.
6. Update the README LA 2028 section with how to run it.

## Constraints

- Python 3, pandas, matplotlib, requests (already in `requirements.txt`). No new dependencies without asking.
- Never key teams on surnames; use player ids.
- Do not hard-code the cut line or event dates that VIS provides.
- Rule values come from the PDF; cite the page in a comment. Where the PDF is ambiguous (see "Open
  questions" in PLAN.md), use the stated default, make it configurable, and say so in your summary.
- Be polite to VIS: cache, no parallel bursts, no polling faster than every few minutes.
- Until early 2027 there is only one counting event (Itapema, Dec 2026), so expect sparse plots.
  Make sure the code handles zero or one event without crashing.

## Done when

- `python la2028/plot_race.py` produces two PNGs without errors.
- `pytest la2028/tests` passes.
- Your summary lists any rule you could not implement or had to guess.

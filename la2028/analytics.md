# Match analytics plan

What decides who wins a match, on average? This file is the plan. None of the analysis below is
built yet. The data it needs is captured (section 1), so nothing here has to be decided now.

Owner's goal: a factor analysis or SHAP feature-importance view of what drives winning, a plot of
countries sorted by their effect, and the same for weather.

## 1. Data already captured (archive, per counted event)

Frozen per event on the `data` branch once final; see `la2028/data/archive/README.md` for every
column.

| Factor | Where |
|---|---|
| Winner, sets won, points per set, set durations | `matches.csv` |
| Home flag per team per match (team NOC = host federation code) | `matches.csv`: `home_a`, `home_b` |
| City, country of the event | `matches.csv`, `tournament.csv` |
| Pre-event strength: entry position, entry points | `teams.csv` |
| Height (cm) and age (years) per player, team means | `teams.csv` |
| Per-match stats per player and team: scoring, attack, block, serve, dig, reception, set | `match_player_stats.csv`, `match_team_stats.csv` |
| Weather per hour at the court and at each match (temperature, humidity, wind, WBGT) | `weather_hourly.csv`, `match_weather.csv` |

Known gaps:
- Height: VIS has both players' heights for only about 17 of 40 teams at Itapema (women).
  Models that need height lose about half the teams.
- History starts 1 Dec 2026, so "last N tournaments" features are thin until spring 2027.
  Optional fix: backfill 2025-26 events from VIS into a separate history folder (not counted
  for the ranking). The same backfill gives a pilot dataset of several thousand matches.
- Weather is Open-Meteo model data for the court's grid cell, not on-court measurements.
  Wind is the least reliable.

## 2. Ground rules

- One row per match per orientation: features are team A minus team B, and each match appears
  both ways (A-B and B-A) so neither side is favoured. Report results per match, not per row.
- No leakage: features use only information from before the match. Stats from the match itself
  (points scored, kills) are the outcome in disguise and are never features.
- Strength is always in the model. Without it, every factor that correlates with good teams
  looks important. Two complementary controls:
  1. a strength measure: entry points (or ranking points before the match);
  2. each team (or country) as its own baseline, so an effect comes from the same team under
     different conditions (e.g. home vs away).
- Split by time (train on earlier events, test on later ones), not at random.
- SHAP shows what a model relies on, not cause and effect.

## 3. Features (not built)

Built from the archive at analysis time, so every choice below is a setting, not a data
decision.

- Strength: entry points difference.
- Home: `home` for A minus B (values -1, 0, 1).
- Height difference, age difference (team means; blank stays missing).
- Stats from previous tournaments: per-match averages over the last N events the team played,
  for scoring, attack, block, serve, dig (and their point/fault rates). Try N = 1, 2, 3, 4;
  pick by out-of-sample fit. Team stats, and player stats (each player's own last N events,
  which survives a partner change).
- Weather: see section 5.

## 4. Country effects

Two different questions:

1. Home advantage: does a team do better in its own country? One effect pooled over all teams,
   countries and both genders. Estimated from the same teams home vs away (team baseline), so
   strong and weak hosts are each their own control.
2. Per-country effect: do a country's teams win more than their strength predicts? Mixed-effects
   (hierarchical) logistic model with a random effect per country, pooled over genders, so
   countries with few matches are pulled toward the average instead of showing extreme values.

Plot: countries sorted by effect, each a point with an uncertainty bar. A per-country home effect
only exists for countries that host events.

## 5. Weather: raw vs conditioning

Owner's idea:
1. For each country, a typical weather the athletes are used to.
2. For each match, the weather conditioning: the match weather minus that typical weather.
3. Compare raw weather and conditioning as separate factors and see which explains more.
4. Pool the conditioning effect across teams and genders.

Why conditioning is promising: both teams play in the same raw weather, so raw weather can only
matter through interactions (a team type that does better in heat). Conditioning differs between
the two teams (a hot day is normal for one and unusual for the other), so the difference
(A's delta minus B's delta) works as a direct factor. Pooling one slope across all teams and both
genders (point 4) is what makes it estimable; per-country slopes can be added with shrinkage, as
in section 4.

Choices to make when building it (open):
- What "typical weather" means. Three options, can be compared:
  - (a) average weather at events held in that country. Simple, but most countries host no
    events, and events run in the warm season, so it is biased.
  - (b) climate of the home country for the training months (Open-Meteo historical data at a
    reference location per country, e.g. the capital or main beach venue; an assumption to
    document).
  - (c) each team's own exposure: the average weather of its previous matches. Works for every
    team, but depends on its schedule.
- Reference location for (b), owner's rule, in priority order:
  1. the country's main beach volleyball city (where its top teams train or the sport is
     centred), found by a web search, with the source recorded;
  2. if the search is inconclusive: a city in that country that has hosted an international
     tour event (World Tour / Beach Pro Tour Elite or Challenge, or a World Championships),
     taken from the VIS calendar. If several, the one that hosted most often; ties go to the
     most recent;
  3. if the country never hosted: the largest coastal city;
  4. if the country has no coast: its most popular summer city.
  Kept as a reviewed table (`la2028/data/country_reference_city.csv`: NOC, city, lat, lon, rule
  used (1-4), source URL or VIS event numbers, note), one row per NOC that appears in the archive. The owner reviews
  it before use. Expected example: USA -> southern California (rule 1), not New York.
- Model comparing the definitions (owner's request): logistic regression on the differences
  (A minus B), with strength (entry points), raw match WBGT and wind (as interactions only, see
  above), and the conditioning delta from (a), (b) and (c).
  - Fit each delta alone, then all three together.
  - The three deltas will be strongly correlated, so in the combined model use L2
    regularisation and report correlations and variance inflation; judge mainly by
    out-of-sample log loss (time split) and by which single delta fits best.
  - Pooled across teams and both genders (one slope per delta), with a gender interaction as a
    check.
  - Needs many events with different weather. With only the 2026-27 season it will be
    underpowered; the 2025-26 backfill helps.
- Which weather measure: WBGT (heat stress, combines temperature, humidity, sun), and wind on
  its own. Temperature and humidity separately only if WBGT is not enough.
- Expect wide uncertainty: weather varies little within an event, so most of the signal comes
  from differences between events (about 15 counted events a season).

## 6. Models and plots (not built)

1. Logistic regression on the differences: effect sizes with uncertainty. First model.
2. Mixed-effects logistic: team and country baselines, home effect, country effects with
   shrinkage, conditioning slope.
3. Gradient boosting + SHAP: what the model relies on, and interactions. Compare against model 1.
4. Factor analysis: compress the correlated stats (scoring, attack, serve, ...) into a few
   factors before modelling.

Plots: SHAP summary; countries sorted by effect with uncertainty bars; home effect overall;
raw weather vs conditioning effect; win probability vs entry-points difference (baseline).

## 7. Not implemented (checklist)

- [ ] Optional backfill of 2025-26 events from VIS (history and pilot data).
- [ ] Feature builder: one row per match per orientation, pre-match features only, window N as a
      setting.
- [ ] Typical-weather reference per country (options a, b, c) and the conditioning feature.
- [ ] Reference-city table for option (b): main beach volleyball city by web search (source
      recorded), else a past international tour host city (VIS), else largest coastal city, else
      most popular summer city. Owner reviews it.
- [ ] Logistic model comparing the conditioning definitions (a), (b), (c), alone and combined.
- [ ] Baseline model: strength only. Every other model is compared against it.
- [ ] Logistic and mixed-effects models; home effect; country effects with shrinkage.
- [ ] Gradient boosting + SHAP; factor analysis of the stats.
- [ ] Plots listed in section 6.

## 8. Set-margin model: implementation plan

Decided with the owner (22 Dec 2026): the unit is the **set**, not the match. More rows, and it
can show team habits by set: slow starters (set 1) and teams that fade or rise in set 3.

### 8.1 Label

One row per set per orientation (A-B and B-A, ground rules in section 2):

- `points_won`, `points_lost` for team A in that set, and `set_no` (1, 2, 3).
- Reported outcome: set point difference = `points_won - points_lost`.
- Modelled outcome: each rally is a trial won by A with probability p, so A's points in a set are
  binomial (`points_won` of `points_won + points_lost`). The expected set difference follows from
  p and the set length. This handles the 15-point third set and deuce sets without rescaling.
  (Approximation: rallies are not independent; the serving side matters. Fine for a first model.)
- Matches without set scores (forfeit, retirement) are left out, never filled with zero.

### 8.2 Logistic regression or hierarchical Bayes?

They are the same model at two levels of effort, so this is a sequence, not a choice:

    logit(p) = strength_A - strength_B + home + set_no effect
               + team set-1 / set-3 effects + country + weather terms

- **Regularised logistic regression (first).** L2 penalties shrink the team, set and country
  effects toward zero. That is the same as a hierarchical model with fixed prior widths.
  Fast, no new dependency (Newton's method in numpy), easy to test.
- **Hierarchical Bayes (second).** The same formula, but the prior widths (how much teams,
  set habits and countries really differ) are learned from the data, and every effect gets an
  interval. The owner's country plot needs those intervals, and set-3 effects rest on few sets
  per team, where partial pooling matters most. Needs a new dependency (PyMC, or Stan via
  cmdstanpy): owner approval, pinned with hashes, pip-audit clean.

Go to Bayes once the logistic version shows which terms are worth keeping.

### 8.3 Pitfalls the design must handle

- Sets in one match are not independent. Validation keeps whole events together: train on
  earlier events, test on the next one. Never split sets of a match across train and test.
- Third sets happen only when sets 1-2 split, so they come from closer matches. A team's set-3
  effect is measured against what the matchup predicts, never against its raw average.
- Pre-match prediction cannot use the result of set 1. Momentum (previous set's margin as a
  feature) is a later, separate model that needs set-by-set simulation.
- Strength must be in the model (section 2), or set habits absorb team quality.

### 8.4 Phases

**Phase 0: data**
- [ ] Fix the archive: `duration_min` (sum of set durations) and `start_time_local` are empty for
      every match; the match-average weather columns are empty as a result.
- [ ] Check what VIS means by `nbRallies`, `nbMatches`, `nbSets` in team stats (values look like
      the two players' rows added together, and `nbRallies` is far above the rally count).
      Mark them unreliable until explained.
- [ ] Backfill 2025-26 Beach Pro Tour events (Elite, Challenge, Finals, Worlds) into the same
      archive format. Two Itapema draws (about 64 matches each) are too few to fit team effects.
- [ ] Set table: one row per set per orientation, built from `matches.csv`, with set number,
      points, home flags, and the match's event, round and date.

**Phase 1: baseline (no new dependency)**
- [ ] Binomial logistic with team strength only (a points-level Bradley-Terry model). Strength is
      per team, allowed to drift between events.
- [ ] Compare with the entry-points baseline: point log loss, set-margin mean absolute error.

**Phase 2: set habits and context (no new dependency)**
- [ ] Add set number, team set-1 and set-3 effects (L2-shrunk), home flag, country effects.
- [ ] Keep a term only if it improves held-out log loss on later events.

**Phase 3: hierarchical Bayes (needs dependency approval)**
- [ ] Same formula with learned prior widths; team, set-habit and country effects with intervals.
- [ ] Plots: countries sorted by effect with intervals; teams' set-1 and set-3 effects with
      intervals; home effect.

**Phase 4: match predictions**
- [ ] Simulate best-of-3 from the per-set p to get P(win) and the expected margin.
- [ ] Check calibration on held-out events (predicted vs actual win rate by bin), Brier score.

Weather terms (section 5) join in phase 2 or 3, once the reference-city table is reviewed.

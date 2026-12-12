"""Plot the road to LA28: today -> Olympic Games, with major beach events.

Usage (from the repo root):
    python la2028/plot_timeline.py [--today YYYY-MM-DD] [--no-challenge]

Writes la2028/output/calendar.csv and la2028/output/timeline.png.
"""
import argparse
from datetime import date, timedelta
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

import ranking
import rules
import vis

HERE = Path(__file__).parent
CALENDAR = HERE / "output" / "calendar.csv"
TIMELINE = HERE / "output" / "timeline.png"
RANKING_TYPES = {vis.TYPE_WORLD_CHAMPS: "World Championships",
                 vis.TYPE_BEACH_ELITE: "Beach Elite",
                 vis.TYPE_CHALLENGE: "Challenge",
                 vis.TYPE_WORLD_SERIES: "Beach World Series"}


def load_events(today: date) -> pd.DataFrame:
    raw = pd.DataFrame(vis.tournaments(str(today - timedelta(days=7)), str(rules.GAMES[1])))
    df = raw[raw["type"].isin(RANKING_TYPES)].copy()
    df["start"] = pd.to_datetime(df["startDateMainDraw"]).dt.date
    df["end"] = pd.to_datetime(df["endDateMainDraw"]).dt.date
    df = df[df["end"] >= today]
    # One row per event: men's and women's draws share a code apart from the M/W prefix.
    df["key"] = df["code"].where(df["code"].str[0].isin(["M", "W"]), "?" + df["code"]).str[1:]
    df["gender"] = df["gender"].map({0: "M", 1: "W"})
    ev = (df.groupby("key")
            .agg(name=("name", "first"), type=("type", "first"), start=("start", "min"),
                 end=("end", "max"), genders=("gender", lambda g: "".join(sorted(set(g)))),
                 country=("countryCode", "first"))
            .reset_index().sort_values("start"))
    ev["category"] = ev["type"].map(RANKING_TYPES)
    ev["label"] = (ev["name"].str.replace(r"^(BPT |Beach )?Elite( -)? ", "", regex=True)
                             .str.replace("FIVB Beach Volleyball ", "")
                             .str.replace("Beach World Series ", "World Series ", regex=False)
                             .str.strip())
    ev.loc[ev["label"].str.fullmatch(r"-?\s*Europe"), "label"] = "Europe (TBC)"
    ev.loc[ev["genders"] != "MW", "label"] += " (" + ev["genders"] + ")"
    return ev


def write_calendar(ev: pd.DataFrame, today: date, path: Path | None = None) -> Path:
    """Overwrite calendar.csv. as_of is the UTC run date on every row."""
    path = path or CALENDAR
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = ev.drop(columns="key") if "key" in ev.columns else ev.copy()
    frame.insert(0, "as_of", today.isoformat())
    frame.to_csv(path, index=False)
    return path


# Same 18 pt body, 20 pt title, 2400 px and cream as the race plot.
_FONT = 18
_TITLE = 20
_WIDTH = 2400 / 120
_PAGE = "#F3E7CF"
_CREAM = "#FBF6EC"
_INK = "#222222"


def plot(ev: pd.DataFrame, today: date, show_challenge: bool) -> plt.Figure:
    fig, ax = plt.subplots(figsize=(_WIDTH, 13))
    fig.patch.set_facecolor(_PAGE)
    ax.set_facecolor(_CREAM)
    x0, x1 = today - timedelta(days=10), rules.GAMES[1] + timedelta(days=90)

    # Rule-based windows from the LA28 qualification document
    ax.axvspan(rules.RANKING_CUTOFF_WINDOW[0], rules.RANKING_CUTOFF_WINDOW[1], color="#C4B79A", alpha=0.45)
    ax.text(rules.RANKING_CUTOFF_WINDOW[0], 0.97, "Olympic Ranking\ncut-off\n(29 Feb - 31 Mar 2028, TBC)\n14 places",
            transform=ax.get_xaxis_transform(), fontsize=_FONT, va="top")
    for i, (name, s, e) in enumerate(rules.Q_SERIES):
        ax.axvspan(s, e + timedelta(days=1), color="tab:purple", alpha=0.6)
        ax.text(s, 0.02 + 0.28 * i, name, rotation=90, transform=ax.get_xaxis_transform(), fontsize=_FONT,
                color="tab:purple", ha="right", va="bottom")
    ax.axvspan(rules.GAMES[0], rules.GAMES[1], color="red", alpha=0.3)
    ax.text(rules.GAMES[1] + timedelta(days=3), 0.55, "LA28 Olympic Games\n14-30 Jul 2028",
            transform=ax.get_xaxis_transform(), fontsize=_FONT, color="darkred",
            va="center", ha="left", weight="bold")
    ax.axvline(rules.SPORT_ENTRIES_DEADLINE, color="darkred", linestyle=":", linewidth=1.5)

    # Tournaments from VIS
    # Events finishing the same day share one line and one label
    elite = (ev[ev["category"] == "Beach Elite"]
             .groupby("end", as_index=False).agg(start=("start", "min"), label=("label", " + ".join)))
    for i, r in enumerate(elite.itertuples()):
        live = r.start <= today <= r.end
        ax.axvline(r.end, color="tab:blue", linestyle="-" if live else ":", linewidth=3, alpha=0.8)
        ax.text(r.end + timedelta(days=3 if live else -3), 0.03 + 0.16 * (i % 3),
                r.label, rotation=90,
                transform=ax.get_xaxis_transform(), fontsize=_FONT, color="tab:blue",
                ha="left" if live else "right", va="bottom",
                weight="bold" if live else "normal")
    for r in ev[ev["category"] == "World Championships"].itertuples():
        ax.axvspan(r.start, r.end + timedelta(days=1), color="tab:orange", alpha=0.6)
        where = f"{r.country} " if r.country else ""
        ax.text(r.end + timedelta(days=3), 0.90,
                f"Worlds {where}{r.start.day}-{r.end.day} {r.end:%b %Y}",
                transform=ax.get_xaxis_transform(), fontsize=_FONT, color="tab:orange", va="top", ha="left",
                weight="bold")
    for r in ev[ev["category"] == "Beach World Series"].itertuples():
        ax.axvspan(r.start, r.end + timedelta(days=1), color="tab:cyan", alpha=0.55)
        city = str(r.label).removeprefix("World Series ").strip()
        ax.text(r.end + timedelta(days=3), 0.78, f"WS {city}",
                transform=ax.get_xaxis_transform(), fontsize=_FONT, color="tab:cyan", va="center", ha="left")
    if show_challenge:
        for r in ev[ev["category"] == "Challenge"].itertuples():
            ax.plot([r.end, r.end], [0, 0.03], color="tab:green", linewidth=3,
                    transform=ax.get_xaxis_transform())

    # Same date the race plot uses: last published counting event, not youth or national events.
    last = ranking.last_published_counting_end(ev)
    if last is not None and last < rules.RANKING_CUTOFF_WINDOW[0]:
        ax.axvspan(last + timedelta(days=3), rules.RANKING_CUTOFF_WINDOW[0], facecolor="none",
                   hatch="//", edgecolor="#C9BBA4", linewidth=0)
        ax.text(last + timedelta(days=10), 0.75, f"FIVB calendar not yet\npublished after {last:%d %b %Y}",
                transform=ax.get_xaxis_transform(), fontsize=_FONT, color="gray")

    ax.axvline(today, color="k", linewidth=3)
    ax.text(today, 0.98, f"Today {today:%d %b %Y}", transform=ax.get_xaxis_transform(),
            fontsize=_FONT, color=_INK, va="top", ha="left")

    ax.set_xlim(x0, x1)
    ax.set_yticks([])
    ax.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b\n%Y"))
    ax.grid(axis="x", color="#E4D7BC")
    for spine in ax.spines.values():
        spine.set_color("#C4B89A")
    handles = [plt.Line2D([], [], color="tab:blue", linestyle=":", linewidth=3, label="Beach Elite (counts for ranking)"),
               plt.Rectangle((0, 0), 1, 1, color="tab:orange", alpha=0.6, label="World Championships"),
               plt.Rectangle((0, 0), 1, 1, color="tab:cyan", alpha=0.55,
                             label="Beach World Series" + ("" if rules.COUNT_WORLD_SERIES else " (not counted)"))]
    if show_challenge and (ev["category"] == "Challenge").any():
        handles.append(plt.Line2D([], [], color="tab:green", linewidth=3, label="Challenge (counts for ranking)"))
    handles += [plt.Rectangle((0, 0), 1, 1, color="gray", alpha=0.25, label="Ranking cut-off window"),
                plt.Rectangle((0, 0), 1, 1, color="tab:purple", alpha=0.6, label="Olympic Q-Series (3 places)"),
                plt.Line2D([], [], color="darkred", linestyle=":", label="Sport entries deadline (26 Jun 2028)")]
    ax.tick_params(labelsize=_FONT, colors=_INK)
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.0, -0.08), ncol=3, fontsize=_FONT, frameon=False)
    day = rules.as_of_label(today).removeprefix("as of ")
    ax.set_title(f"LA 2028 Timeline - {day}", fontsize=_TITLE, color=_INK, pad=4)
    fig.tight_layout(pad=0.35)
    return fig


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--today", type=date.fromisoformat, default=rules.utc_today())
    p.add_argument("--no-challenge", action="store_true", help="hide Challenge events")
    a = p.parse_args()

    ev = load_events(a.today)
    write_calendar(ev, a.today)
    fig = plot(ev, a.today, not a.no_challenge)
    out = TIMELINE
    fig.savefig(out, dpi=120, bbox_inches="tight", pad_inches=0.15, facecolor=fig.get_facecolor())
    print(f"{len(ev)} events -> {out}")
    print(ev[["start", "end", "category", "label", "genders"]].to_string(index=False))


if __name__ == "__main__":
    main()

from datetime import date
from pathlib import Path

import update


def test_site_is_the_page_and_the_three_plots(tmp_path: Path) -> None:
    for name in update.SITE_PLOTS:
        (tmp_path / name).write_bytes(b"png")
    (tmp_path / "estimates.csv").write_text("not-a-plot", encoding="utf-8")
    (tmp_path / "la28.sqlite").write_bytes(b"db")
    dest = tmp_path / "site"
    update.build_site(date(2026, 12, 12), source=tmp_path, dest=dest)

    assert sorted(p.name for p in dest.iterdir()) == [
        "index.html", "race_men.png", "race_women.png", "sand.png", "timeline.png",
    ]
    html = (dest / "index.html").read_text(encoding="utf-8")
    assert "<title>LA 2028 Beach Volleyball Olympic Race</title>" in html
    assert "LA 2028 Beach Volleyball Olympic Race</h1>" in html
    assert "visually-hidden" in html
    assert "system-ui, -apple-system" in html
    assert "as of 12 Dec 2026 (UTC)" not in html
    assert "__AS_OF__" not in html
    assert 'href="race_women.png"' in html and 'src="race_women.png"' in html
    assert 'href="race_men.png"' in html and 'src="race_men.png"' in html
    assert 'href="timeline.png"' in html and 'src="timeline.png"' in html
    assert 'url("sand.png")' in html
    assert "max-width: 1800px" in html
    assert "est. = unofficial estimate, not an official FIVB/IOC ranking." in html
    assert "https://stillmed.olympics.com/media/Documents/Olympic-Games/LA28/VBV-LA28-Qualification-System.pdf" in html
    assert "Weather data by Open-Meteo.com" not in html
    assert "<script" not in html.lower()
    assert "http://" not in html


def test_men_plot_comes_before_women():
    html = (Path(__file__).resolve().parents[1] / "site" / "index.html").read_text(encoding="utf-8")
    assert html.index('src="race_men.png"') < html.index('src="race_women.png"')

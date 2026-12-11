"""Cache behaviour for the VIS client. No network: request_json is replaced."""
import json

import vis


def _patch(monkeypatch, tmp_path, payload):
    monkeypatch.setattr(vis, "CACHE_DIR", tmp_path)
    calls = {"n": 0}

    def fake(xml_request, timeout=30):
        calls["n"] += 1
        return payload

    monkeypatch.setattr(vis, "request_json", fake)
    return calls


def test_cache_is_keyed_by_the_request(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, {"data": []})
    vis.team_results(1)
    vis.team_results(2)
    vis.team_results(1)
    assert calls["n"] == 2


def test_unfinished_event_is_refetched_after_the_ttl(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, {"data": [
        {"rank": None, "earnedPointsTeam": None, "noPlayer1": 1, "noPlayer2": 2},
    ]})
    monkeypatch.setattr(vis, "CACHE_TTL", 300)
    vis.team_results(5, finished=False)
    vis.team_results(5, finished=False)
    assert calls["n"] == 1
    monkeypatch.setattr(vis, "CACHE_TTL", 0)
    vis.team_results(5, finished=False)
    assert calls["n"] == 2


def test_finished_event_with_results_is_kept(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, {"data": [
        {"rank": 1, "earnedPointsTeam": 1200, "noPlayer1": 1, "noPlayer2": 2},
    ]})
    vis.team_results(9, finished=True)
    monkeypatch.setattr(vis, "CACHE_TTL", 0)
    vis.team_results(9, finished=True)
    assert calls["n"] == 1
    stored = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert stored["permanent"] is True
    assert "NoTournament=\"9\"" in stored["request"]


def test_finished_flag_without_published_points_is_not_permanent(tmp_path, monkeypatch):
    calls = _patch(monkeypatch, tmp_path, {"data": [
        {"rank": None, "earnedPointsTeam": None, "noPlayer1": 1, "noPlayer2": 2},
    ]})
    vis.team_results(7, finished=True)
    monkeypatch.setattr(vis, "CACHE_TTL", 0)
    vis.team_results(7, finished=True)
    assert calls["n"] == 2


def test_results_published_ignores_entries_that_did_not_play():
    assert vis.results_published({"data": [{"rank": None, "earnedPointsTeam": None}]}) is False
    assert vis.results_published({"data": [
        {"rank": None, "earnedPointsTeam": None},
        {"rank": 1, "earnedPointsTeam": 1200},
    ]}) is True

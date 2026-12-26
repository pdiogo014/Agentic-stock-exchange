"""The file of the Research page."""
import json

import pytest

from tools.research_page import PAGE, add, check, main


def study(name="x", **changes):
    point = {"label": "No delay", "gain": 20.1, "worst_drop": -12.9, "sharpe": 1.1}
    return {"name": name, "strategy": "Trend", "question": "?", "answer": "Yes.", "market": "m", "start": "2021-01-01",
            "end": "2026-11-30", "orders": 10, "varies": "Delay", "points": [point], "notes": [], **changes}


def test_refuses_a_study_with_something_missing():
    bad = study()
    del bad["answer"]
    with pytest.raises(ValueError, match="x: answer missing"):
        check(bad)
    with pytest.raises(ValueError, match="sharpe of a point missing"):
        check(study(points=[{"label": "1 s", "gain": 1, "worst_drop": -1}]))


def test_a_study_with_curves_needs_one_gain_a_day():
    curve = {"label": "Slow", "gains": [0.01, 0], "before": [0.01, 0], "trades": [["2026-11-29 08:00", "BTC", 1, 0.01, "2026-11-20 00:00"]]}
    new = study(start="2026-11-29", capital=10_000, curves=[curve])
    for key in ("orders", "varies", "points"):
        del new[key]
    assert check(new) == new
    with pytest.raises(ValueError, match="for 1 days at most"):
        check({**new, "start": "2026-11-30"})
    with pytest.raises(ValueError, match="one gain a day"):
        check({**new, "curves": [{**curve, "before": [0.01]}]})
    with pytest.raises(ValueError, match="trades of a curve missing"):
        check({**new, "curves": [{k: v for k, v in curve.items() if k != "trades"}]})


def test_the_same_name_is_replaced_in_its_place():
    assert add([{"name": "a", "v": 1}, {"name": "b"}], {"name": "a", "v": 2}) == [{"name": "a", "v": 2}, {"name": "b"}]
    assert add([{"name": "a"}], {"name": "b"}) == [{"name": "a"}, {"name": "b"}]


def test_the_script_keeps_what_was_there(tmp_path):
    page = tmp_path / "results.json"
    for name in ("one", "two"):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(study(name)))
        main([str(path)], page)
    assert [s["name"] for s in json.loads(page.read_text())] == ["one", "two"]


def test_the_page_of_the_repository_is_valid():
    studies = json.loads(PAGE.read_text())
    assert studies
    for s in studies:
        check(s)

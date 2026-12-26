"""Put results on the Research page of the site.

Usage: uv run python tools/research_page.py study.json [another.json ...]

Each file is a study: the gain a year of one strategy at several delays or with several
rivals ("points"), or the account of a few strategies day by day ("curves"). They go to site/static/research/results.json. A study already there with the
same name is replaced, in the same place.
"""
import argparse
import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.experiment.result import ROOT

PAGE = ROOT / "site" / "static" / "research" / "results.json"
NEEDED = ("name", "strategy", "question", "answer", "market", "start", "end", "notes")
NEEDED_POINTS = ("orders", "varies", "points")
NEEDED_CURVES = ("capital", "curves")
NEEDED_POINT = ("label", "gain", "worst_drop", "sharpe")
NEEDED_CURVE = ("label", "gains", "before", "trades")


def check(study):
    """The study, if the page can draw it."""
    rest = NEEDED_CURVES if "curves" in study else NEEDED_POINTS
    missing = [key for key in (*NEEDED, *rest) if key not in study]
    missing += [f"{key} of a point" for key in NEEDED_POINT if any(key not in p for p in study.get("points", []))]
    missing += [f"{key} of a curve" for key in NEEDED_CURVE if any(key not in c for c in study.get("curves", []))]
    if missing:
        raise ValueError(f"{study.get('name')}: {', '.join(missing)} missing")
    days = (date.fromisoformat(study["end"]) - date.fromisoformat(study["start"])).days + 1
    for c in study.get("curves", []):
        if not 0 < len(c["gains"]) == len(c["before"]) <= days:
            raise ValueError(f"{study['name']}: {c['label']} needs one gain a day, for {days} days at most")
    return study


def add(studies, new):
    """The list with the new study, in the place of the old one of that name or at the end."""
    names = [s["name"] for s in studies]
    if new["name"] in names:
        return [new if s["name"] == new["name"] else s for s in studies]
    return [*studies, new]


def save(page, studies):
    """One study a line, since the curves have thousands of numbers."""
    lines = ",\n".join(json.dumps(s, separators=(",", ":"), ensure_ascii=False) for s in studies)
    tmp = page.with_suffix(".tmp")
    tmp.write_text(f"[\n{lines}\n]\n")
    tmp.replace(page)


def main(argv=None, page=PAGE):
    parser = argparse.ArgumentParser(description="Put results on the Research page of the site.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    studies = json.loads(page.read_text()) if page.exists() else []
    for path in args.files:
        studies = add(studies, check(json.loads(path.read_text())))
    save(page, studies)
    print(f"{page}: {', '.join(s['name'] for s in studies)}")


if __name__ == "__main__":
    main()

"""Put results on the Research page of the site.

Usage: uv run python tools/research_page.py study.json [another.json ...]

Each file is a study: the gain a year of one strategy at several delays or with several
rivals. They go to site/static/research/results.json. A study already there with the
same name is replaced, in the same place.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.experiment.result import ROOT, write_json

PAGE = ROOT / "site" / "static" / "research" / "results.json"
NEEDED = ("name", "strategy", "question", "answer", "market", "start", "end", "orders", "varies", "points", "notes")
NEEDED_POINT = ("label", "gain", "worst_drop", "sharpe")


def check(study):
    """The study, if the page can draw it."""
    missing = [key for key in NEEDED if key not in study]
    missing += [f"{key} of a point" for key in NEEDED_POINT if any(key not in p for p in study.get("points", []))]
    if missing:
        raise ValueError(f"{study.get('name')}: {', '.join(missing)} missing")
    return study


def add(studies, new):
    """The list with the new study, in the place of the old one of that name or at the end."""
    names = [s["name"] for s in studies]
    if new["name"] in names:
        return [new if s["name"] == new["name"] else s for s in studies]
    return [*studies, new]


def main(argv=None, page=PAGE):
    parser = argparse.ArgumentParser(description="Put results on the Research page of the site.")
    parser.add_argument("files", nargs="+", type=Path)
    args = parser.parse_args(argv)
    studies = json.loads(page.read_text()) if page.exists() else []
    for path in args.files:
        studies = add(studies, check(json.loads(path.read_text())))
    write_json(page, studies)
    print(f"{page}: {', '.join(s['name'] for s in studies)}")


if __name__ == "__main__":
    main()

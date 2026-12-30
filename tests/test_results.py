"""The published results are data too: keep the copies and the README's claims in step."""

import json
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_demo_uses_the_published_study():
    study = json.loads((ROOT / "results/study.json").read_text("utf-8"))
    demo = json.loads((ROOT / "web/public/data/study.json").read_text("utf-8"))
    assert study == demo
    runs = {p.stem for p in (ROOT / "web/public/data/runs").glob("*.json")}
    assert runs == {"baseline", *(case["id"] for case in study["cases"])}


def test_placebo_uses_the_best_site_of_the_study():
    study = json.loads((ROOT / "results/study.json").read_text("utf-8"))
    placebo = json.loads((ROOT / "results/placebo.json").read_text("utf-8"))
    best = next(c for c in study["cases"] if c["id"] == "service-best")
    assert placebo["contrast"] == best["scenario"]

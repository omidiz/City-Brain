"""The five questions the project sets out to answer."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..city.network import BRIDGE, City
from ..optimize.facility import suggest_centres
from ..optimize.headway import suggest_headways
from ..scenario import Scenario
from .experiments import Run, baseline_run, replicate

QUESTIONS = ("metro", "school", "service", "waiting", "closure")
PLANNING_SEED = 0  # advice is computed on this population and judged on others


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    title: tuple[str, str]  # (en, fa)
    scenario: Scenario
    note: dict | None = None


def bridges(city: City) -> list[int]:
    """Road ids of the bridges, south to north."""
    roads = np.unique(city.link_road[city.link_class == BRIDGE])
    y = [city.node_xy[city.link_from[city.link_road == r], 1].mean() for r in roads]
    return [int(roads[i]) for i in np.argsort(y)]


def build_cases(base: Run) -> list[Case]:
    city = base.model.city
    south, middle, _ = bridges(city)
    cases = [
        Case("metro-millbrook", "metro",
             ("Extend the metro to Millbrook", "امتداد مترو تا آسیاب‌رود"),
             Scenario(new_stations=(6 * 16 + 14,))),
    ]
    for minutes in (-60, -30, 30, 60):
        side_en, side_fa = ("later", "دیرتر") if minutes > 0 else ("earlier", "زودتر")
        fa = str(abs(minutes)).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
        cases.append(Case(
            f"school-{side_en}-{abs(minutes)}", "school",
            (f"School {abs(minutes)} min {side_en}", f"مدرسه {fa} دقیقه {side_fa}"),
            Scenario(school_shift_min=minutes)))
    ranks = (("best", "اول"), ("second", "دوم"), ("third", "سوم"))
    for (en, fa), found in zip(ranks, suggest_centres(base, 1), strict=False):
        cases.append(Case(
            f"service-{en}", "service",
            (f"New service centre, {en} site", f"مرکز خدماتی جدید، گزینه‌ی {fa}"),
            Scenario(service_centers=found["sites"]), found))
    pair = suggest_centres(base, 2, top=1)[0]
    cases.append(Case("service-two", "service",
                      ("Two new service centres", "دو مرکز خدماتی جدید"),
                      Scenario(service_centers=pair["sites"]), pair))
    advice = suggest_headways(base)
    for (en, fa), plan in zip(ranks, advice["plans"], strict=False):
        cases.append(Case(
            f"waiting-{en}", "waiting",
            (f"Reassign the same buses, {en} plan", f"بازآرایی همان اتوبوس‌ها، طرح {fa}"),
            Scenario(headways_min=plan["headways_min"]), {"fleet": advice["fleet"], **plan}))
    cases += [
        Case("closure-bridge", "closure", ("Close the middle bridge", "بستن پل میانی"),
             Scenario(closed_roads=(middle,))),
        Case("closure-south", "closure", ("Close the south bridge", "بستن پل جنوبی"),
             Scenario(closed_roads=(south,))),
    ]
    return cases


def run_study(seeds: int = 5, n_persons: int = 20_000) -> dict:
    cases = build_cases(baseline_run(PLANNING_SEED, n_persons))
    base, changes = replicate([c.scenario for c in cases], range(1, seeds + 1), n_persons)
    return {
        "seeds": seeds,
        "persons": n_persons,
        "baseline": base,
        "cases": [
            {"id": c.id, "question": c.question, "title": {"en": c.title[0], "fa": c.title[1]},
             "scenario": c.scenario.model_dump(), "note": c.note, "change": change}
            for c, change in zip(cases, changes, strict=True)
        ],
    }

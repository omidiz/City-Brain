"""Whole-model behaviour on a reduced population."""

from itertools import combinations

import numpy as np
import pytest

from citybrain.engine import CAR
from citybrain.experiments import baseline_run, interval, run_scenario
from citybrain.metrics import compare
from citybrain.network import BRIDGE
from citybrain.optimize.facility import p_median
from citybrain.optimize.headway import allocate, suggest_headways
from citybrain.scenario import Scenario

N = 5000


@pytest.fixture(scope="module")
def base():
    return baseline_run(0, N)


def change(base, **what):
    run = run_scenario(Scenario(**what), 0, N)
    return run, compare(run.model, base.outcome, run.outcome)


def test_baseline_settles_and_everybody_gets_home(base):
    assert base.learned.gaps[-1] < 0.03
    assert base.outcome.scalars["unfinished"] == 0
    for day in base.learned.days:
        assert (day.arrival >= day.departure).all() and (day.departure >= 0).all()


def test_doing_nothing_changes_nothing(base):
    _, diff = change(base)
    assert all(v == 0 for v in diff["scalars"].values())
    assert diff["better_off"] == diff["worse_off"] == 0


def test_closed_bridge_carries_no_cars_and_hurts(base):
    city = base.model.city
    road = int(city.link_road[np.flatnonzero(city.link_class == BRIDGE)[1]])
    run, diff = change(base, closed_roads=(road,))
    links = city.link_road == road
    assert base.outcome.link_flow[links].sum() > 0
    assert run.outcome.link_flow[links].sum() == 0
    cars = run.model.leg_modes(run.learned.plans) == CAR
    assert not np.isin(run.learned.plans.routes[cars], np.flatnonzero(links)).any()
    assert diff["scalars"]["person_cost"] > 0


def test_doubling_frequency_cuts_waiting(base):
    """Also exercises plans that stop being usable when the timetable changes."""
    _, diff = change(base, headways_min={b: 4 for b in ("B1", "B2", "B3", "B4", "B5")})
    assert diff["scalars"]["wait_time"] < -0.5
    assert diff["scalars"]["person_cost"] < 0


def test_new_station_attracts_riders(base):
    _, diff = change(base, new_stations=(6 * 16 + 14,))
    assert diff["scalars"]["metro_riders"] > 0


def test_p_median_matches_brute_force():
    rng = np.random.default_rng(5)
    xy = rng.random((14, 2))
    minutes = 60 * np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
    weight = rng.integers(0, 20, 14).astype(float)
    sites = np.arange(1, 14)
    truth = sorted(
        (np.average(minutes[:, [0, *s]].min(axis=1), weights=weight), s)
        for s in combinations(sites, 2))
    found = p_median(weight, minutes, np.array([0]), 2, sites, top=3)
    assert [f["mean_minutes"] for f in found] == pytest.approx([t[0] for t in truth[:3]])


def test_fleet_allocation_matches_brute_force():
    rng = np.random.default_rng(6)
    cost = rng.integers(10, 1000, (3, 4)).astype(float)
    vehicles = rng.integers(1, 9, (3, 4))
    options = [(i, j, k) for i in range(4) for j in range(4) for k in range(4)
               if vehicles[0, i] + vehicles[1, j] + vehicles[2, k] <= 12]
    total = {o: cost[[0, 1, 2], list(o)].sum() for o in options}
    found = allocate(cost, vehicles, 12, top=3)
    assert [total[f] for f in found] == sorted(total.values())[:3]


def test_suggested_headways_stay_within_the_fleet(base):
    advice = suggest_headways(base)
    assert advice["plans"] and all(p["buses"] <= advice["fleet"] for p in advice["plans"])


def test_interval_covers_and_collapses():
    assert interval([2.0, 2.0, 2.0]) == {"mean": 2.0, "low": 2.0, "high": 2.0}
    r = interval([1.0, 2.0, 3.0])
    assert r["low"] < 0 < 2.0 < r["high"]

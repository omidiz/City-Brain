"""JSON payloads for the map. The static demo and the API serve exactly the same shapes."""

from __future__ import annotations

import numpy as np

from .engine import CAR
from .experiments import N_PERSONS, PEOPLE, Run, baseline_run, run_scenario
from .metrics import compare
from .network import City
from .routing import BIN
from .scenario import Scenario
from .transit import schedule_runs

METRES_PER_DEGREE = 111_320.0
SLOT = 1800  # s
FIRST_HOUR, LAST_HOUR = 5, 24
CAR_SAMPLE = 1800


def lonlat(xy: np.ndarray) -> list:
    """The invented city sits at 0N 0E, in open sea, so it cannot be mistaken for a real one."""
    return np.round(np.asarray(xy) / METRES_PER_DEGREE, 6).tolist()


def city_payload(city: City) -> dict:
    n_roads = city.n_roads
    forward = np.arange(n_roads)  # links 0..R-1 run a -> b, links R..2R-1 run back
    return {
        "nodes": lonlat(city.node_xy),
        "node_district": city.node_district.tolist(),
        "districts": [{"en": en, "fa": fa} for en, fa in city.district_names],
        "roads": [
            {"a": int(city.link_from[i]), "b": int(city.link_to[i]),
             "class": int(city.link_class[i])}
            for i in forward
        ],
        "residential": np.round(city.residential / city.residential.max(), 3).tolist(),
        "jobs": np.round(city.jobs / city.jobs.max(), 3).tolist(),
        "schools": city.schools.tolist(),
        "shops": city.shops.tolist(),
        "service_centers": city.service_centers.tolist(),
        "river": lonlat(city.river),
        "lines": lines_payload(city),
        "slot_seconds": SLOT,
        "first_hour": FIRST_HOUR,
        "last_hour": LAST_HOUR,
        "people": PEOPLE,
        "agents": N_PERSONS,
    }


def lines_payload(city: City) -> list[dict]:
    return [
        {"id": x.id, "mode": x.mode, "stops": list(x.stops), "headway_min": x.headway / 60,
         "color": x.color}
        for x in city.lines
    ]


def _slots(per_bin: np.ndarray) -> np.ndarray:
    k = SLOT // BIN
    grouped = per_bin.reshape(len(per_bin), -1, k).sum(axis=2)
    return grouped[:, FIRST_HOUR * 3600 // SLOT : LAST_HOUR * 3600 // SLOT]


def run_payload(run: Run, base: Run) -> dict:
    model, out = run.model, run.outcome
    flow = _slots(out.link_flow)
    spent = _slots(out.link_flow * out.link_time)
    free = flow * model.free_time[:, None]
    speed = np.divide(free, spent, out=np.ones_like(flow), where=spent > 0)
    change = compare(model, base.outcome, out)
    home = model.pop.home
    by_node, clear = change_by_home(
        home, out.person_cost - base.outcome.person_cost, model.city.n_nodes)
    return {
        "scenario": model.scenario.model_dump(),
        "metrics": {k: round(v, 4) for k, v in out.scalars.items()},
        "change": change,
        "flow": np.round(flow * 3600 / SLOT).astype(int).tolist(),  # vehicles per hour
        "speed": np.round(100 * np.minimum(speed, 1)).astype(int).tolist(),  # % of free flow
        "delay": np.round(_slots(out.delay_by_bin[None])[0], 1).tolist(),  # vehicle-hours
        "home_change": np.round(by_node, 2).tolist(),  # minutes per person and day
        "home_clear": clear.tolist(),
        "lines": lines_payload(model.city),
        "service_centers": model.city.service_centers.tolist(),
        "gap": round(run.learned.gaps[-1], 4),
        "trips": trips_payload(run),
    }


def change_by_home(home: np.ndarray, change: np.ndarray, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Mean change per home node, and whether it stands out from the spread among neighbours.

    A junction has only some eighty simulated residents, so small means are mostly noise. The
    rule of thumb is two and a half standard errors.
    """
    people = np.bincount(home, minlength=n)
    safe = np.maximum(people, 1)
    mean = np.bincount(home, change, minlength=n) / safe
    spread = np.bincount(home, (change - mean[home]) ** 2, minlength=n)
    variance = spread / np.maximum(people - 1, 1)
    return mean, np.abs(mean) > 2.5 * np.sqrt(variance / safe)


def trips_payload(run: Run) -> dict:
    model, day, plans = run.model, run.learned.days[-1], run.learned.day_plans[-1]
    cars = np.flatnonzero(
        (model.leg_modes(plans) == CAR) & (plans.route_len > 0) & (day.arrival >= 0))
    rng = np.random.default_rng(0)
    # Sample people rather than trips, so the same cars appear before and after.
    person_rank = rng.permutation(model.pop.n_persons)[model.pop.leg_person[cars]]
    cars = np.sort(cars[np.argsort(person_rank, kind="stable")[:CAR_SAMPLE]])
    city = model.city
    car_trips = []
    for leg in cars:
        n = plans.route_len[leg]
        links = plans.routes[leg, :n]
        nodes = [int(city.link_from[links[0]]), *city.link_to[links].tolist()]
        car_trips.append([nodes, [*day.enter_time[leg, :n].tolist(), int(day.arrival[leg])]])
    tr = model.transit
    runs = schedule_runs(tr, city, plans.link_time)
    order = np.lexsort((runs.time, runs.run))
    starts = np.flatnonzero(np.diff(runs.run[order], prepend=-1))
    vehicles = [
        [int(runs.run_line[runs.run[ids[0]]]), tr.bp_node[runs.bp[ids]].tolist(),
         runs.time[ids].tolist()]
        for ids in np.split(order, starts[1:])
    ]
    return {"cars": car_trips, "transit": vehicles}


def simulate_payload(scenario: Scenario, progress=None) -> dict:
    return run_payload(run_scenario(scenario, progress=progress), baseline_run())

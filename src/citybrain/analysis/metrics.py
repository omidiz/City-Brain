"""Turn simulated days into numbers and per-link series that can be compared."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..city.population import SERVICE
from ..simulation import choice, routing, transit
from ..simulation.engine import CAR, DAY_END, RIDE, TRANSIT, WALK
from ..simulation.learning import Learned, Model, Plans

LATE = 300.0  # s after the desired arrival before it counts as late
ACCESS_LIMIT, ACCESS_SOFTNESS = 30.0, 4.0  # minutes
INCOME_NAMES = ("low", "middle", "high")


@dataclass
class Outcome:
    """Averages over the reported days. Volumes are in people or vehicles, not agents."""

    scalars: dict[str, float]
    person_cost: np.ndarray  # minutes of generalised travel cost per person and day
    link_flow: np.ndarray  # (link, bin) vehicles
    link_time: np.ndarray  # (link, bin) s
    delay_by_bin: np.ndarray  # vehicle-hours
    access: np.ndarray  # (node,) share of jobs within about 30 min without a car


def measure(model: Model, learned: Learned) -> Outcome:
    parts = [
        _measure_day(model, plans, day)
        for plans, day in zip(learned.day_plans, learned.days, strict=True)
    ]
    scalars = {k: float(np.mean([p[0][k] for p in parts])) for k in parts[0][0]}
    access = job_access(model, learned.plans)
    residents = np.bincount(model.pop.home, minlength=model.city.n_nodes)
    scalars["job_access"] = float(np.average(access, weights=residents))
    mean = [np.mean([p[i] for p in parts], axis=0) for i in range(1, 5)]
    return Outcome(scalars, *mean, access)


def leg_costs(model: Model, plans: Plans, day) -> np.ndarray:
    """Experienced generalised cost of every leg, in minutes."""
    mode = model.leg_modes(plans)
    started = np.where(day.departure >= 0, day.departure, DAY_END)
    seconds = np.where(day.arrival >= 0, day.arrival, DAY_END) - started
    cost = seconds / 60.0  # escorted children: plain time
    cost[mode == WALK] = choice.walk_cost(model.walk_s[mode == WALK])
    cars = np.flatnonzero(mode == CAR)
    cost[cars] = choice.car_cost(
        seconds[cars], model.route_km(plans.routes[cars]), model.parking[cars], model.vot[cars])
    bus = np.flatnonzero(mode == TRANSIT)
    walking = np.maximum(seconds[bus] - day.waiting[bus] - day.in_vehicle[bus], 0)
    weighted = (
        routing.WALK_WEIGHT * walking + routing.WAIT_WEIGHT * day.waiting[bus]
        + day.in_vehicle[bus] + routing.BOARD_PENALTY * plans.rides[bus]
    )
    cost[bus] = choice.transit_cost(weighted, plans.rides[bus], model.vot[bus])
    return cost


def _measure_day(model: Model, plans: Plans, day):
    pop, up = model.pop, 1.0 / model.scale
    mode = model.leg_modes(plans)
    done = day.arrival >= 0
    minutes = (day.arrival - day.departure) / 60.0
    own = model.own
    taste = model.taste[np.arange(pop.n_tours), plans.tour_mode]
    person_cost = np.bincount(pop.leg_person, leg_costs(model, plans, day),
                              minlength=pop.n_persons)
    person_cost += np.bincount(pop.tour_person, taste, minlength=pop.n_persons)

    delay = (day.link_time_sum - day.link_count * model.free_time[:, None]) / 3600.0 * up
    delay_by_bin = delay.sum(axis=0)
    per_hour = delay_by_bin.reshape(-1, 3600 // routing.BIN).sum(axis=1)
    cars = done & (mode == CAR)
    rode = done & (mode == TRANSIT) & (plans.rides > 0)
    service = done & (pop.leg_purpose == SERVICE)
    timed = done & (pop.leg_target >= 0)
    drive_free = np.append(model.free_time, 0.0)[plans.routes[cars]].sum() / 60.0

    def average(values, where):
        return float(values[where].mean()) if where.any() else 0.0

    scalars = {
        "trip_time": average(minutes, done & (mode != RIDE)),
        "car_time": average(minutes, cars),
        "transit_time": average(minutes, rode),
        "share_walk": float(np.mean(mode[own] == WALK)),
        "share_car": float(np.mean(mode[own] == CAR)),
        "share_transit": float(np.mean(mode[own] == TRANSIT)),
        "car_km": float(model.route_km(plans.routes[cars]).sum() * up),
        "car_delay_h": float(delay.sum()),
        "morning_delay_h": float(per_hour[6:10].sum()),
        "worst_hour_delay_h": float(per_hour.max()),
        "congestion_index": float(minutes[cars].sum() / max(drive_free, 1e-9)),
        "wait_time": average(day.waiting / 60.0, rode),
        "left_behind": float(day.denied * up),
        "metro_riders": float(up * sum(
            day.boardings[a : b + 1].sum() for line, a, b in model.transit.directions
            if model.city.lines[line].mode == "metro")),
        "service_time": average(minutes, service),
        "late_share": float(np.mean(
            day.arrival[timed] > pop.leg_target[timed] + LATE)) if timed.any() else 0.0,
        "person_cost": float(person_cost.mean()),
        "unfinished": float((~done).sum()),
    }
    seen = day.link_count > 0
    link_time = np.where(
        seen, day.link_time_sum / np.maximum(day.link_count, 1), model.free_time[:, None])
    return scalars, person_cost, day.link_flow * up, link_time, delay_by_bin


def transit_minutes(model: Model, plans: Plans, hour: int) -> np.ndarray:
    """(node, node) door-to-door minutes on foot and by transit at a given hour."""
    n, tr = model.city.n_nodes, model.transit
    ptr, adj = model.walk_adj
    ride = transit.ride_times(tr, model.city, plans.link_time)
    hours = np.full(n, hour, dtype=np.int64)
    _, prev = routing.transit_trees(
        ptr, adj, model.city.link_to, model.city.link_length / routing.WALK_SPEED,
        tr.stop_ptr, tr.stop_bp, tr.bp_node, tr.bp_last, plans.wait, ride, np.arange(n), hours)
    origin, dest = np.repeat(np.arange(n), n), np.tile(np.arange(n), n)
    parts = routing.extract_itineraries(
        prev, n, model.walk_between, tr.bp_node, origin, origin, dest)
    cost, clock = routing.itinerary_costs(*parts, np.full(n * n, hour), plans.wait, ride)
    walk = model.walk_between.ravel()
    return np.where(np.isfinite(cost), np.minimum(clock, walk), walk).reshape(n, n) / 60.0


def job_access(model: Model, plans: Plans, hour: int = 8) -> np.ndarray:
    """Share of jobs within about 30 minutes without a car.

    The cut-off is gradual, so a one-minute change cannot make the whole centre appear or vanish.
    """
    jobs = model.city.jobs / model.city.jobs.sum()
    minutes = transit_minutes(model, plans, hour)
    return (1.0 / (1.0 + np.exp((minutes - ACCESS_LIMIT) / ACCESS_SOFTNESS))) @ jobs


def change_by_home(
    home: np.ndarray, change: np.ndarray, n: int
) -> tuple[np.ndarray, np.ndarray]:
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


def compare(model: Model, base: Outcome, other: Outcome) -> dict:
    """Scenario minus baseline, including where people gain or lose.

    Gains and losses are not counted person by person: one individual's day varies so much that
    about 13% look better off and 13% worse off even when nothing changes.
    """
    change = other.person_cost - base.person_cost
    pop, city = model.pop, model.city
    district = city.node_district[pop.home]
    by_home, clear = change_by_home(pop.home, change, city.n_nodes)
    at_home, clear_at_home = by_home[pop.home], clear[pop.home]
    return {
        "scalars": {k: other.scalars[k] - base.scalars[k] for k in base.scalars},
        # Shares of residents whose surroundings clearly gain or lose.
        "homes_better": float(np.mean(clear_at_home & (at_home < 0))),
        "homes_worse": float(np.mean(clear_at_home & (at_home > 0))),
        "by_income": [float(change[pop.income == g].mean()) for g in range(3)],
        "by_district": [
            float(change[district == d].mean()) if (district == d).any() else 0.0
            for d in range(len(city.district_names))
        ],
    }

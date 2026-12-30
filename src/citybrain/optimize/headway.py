"""How should a fixed bus fleet be shared between lines to cut waiting?"""

from __future__ import annotations

import math

import numpy as np
from ortools.sat.python import cp_model

from ..analysis.experiments import Run
from ..simulation.engine import TRANSIT
from ..simulation.transit import N_HOURS, ride_times

CHOICES_MIN = (3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20)
LAYOVER = 1.1
PEAK_HOUR = 8


def line_demand(run: Run) -> tuple[np.ndarray, np.ndarray]:
    """People boarding per (line, hour) and people on board per (boarding point, hour)."""
    model, plans = run.model, run.learned.plans
    tr = model.transit
    legs = np.flatnonzero(model.leg_modes(plans) == TRANSIT)
    legs = legs[plans.last_departure[legs] >= 0]
    hour = np.minimum(plans.last_departure[legs] // 3600, N_HOURS - 1).astype(np.int64)
    people = model.pop.leg_party[legs] / model.scale
    boarding = np.zeros((len(model.city.lines), N_HOURS))
    change = np.zeros((tr.n_bp + 1, N_HOURS))
    for r in range(plans.board.shape[1]):
        on = plans.rides[legs] > r
        b, a = plans.board[legs[on], r], plans.alight[legs[on], r]
        np.add.at(boarding, (tr.bp_line[b], hour[on]), people[on])
        np.add.at(change, (b, hour[on]), people[on])
        np.add.at(change, (a, hour[on]), -people[on])
    return boarding, np.cumsum(change, axis=0)[:-1]


def vehicles_needed(run: Run) -> dict[str, float]:
    """Round-trip time in minutes at the morning peak, per bus line."""
    tr = run.model.transit
    ride = ride_times(tr, run.model.city, run.learned.plans.link_time)[:, PEAK_HOUR]
    out: dict[str, float] = {}
    for line, a, b in tr.directions:
        spec = run.model.city.lines[line]
        if spec.mode == "bus":
            out[spec.id] = out.get(spec.id, 0.0) + LAYOVER * ride[a : b + 1].sum() / 60.0
    return out


def allocate(cost: np.ndarray, vehicles: np.ndarray, fleet: int, top: int = 3) -> list[tuple]:
    """Pick one option per line minimising total cost within the fleet; the `top` best."""
    n_lines, n_options = cost.shape
    model = cp_model.CpModel()
    x = [[model.new_bool_var("") for _ in range(n_options)] for _ in range(n_lines)]
    for row in x:
        model.add_exactly_one(row)
    pairs = [(i, j) for i in range(n_lines) for j in range(n_options)]
    model.add(sum(int(vehicles[i, j]) * x[i][j] for i, j in pairs) <= fleet)
    model.minimize(sum(int(round(cost[i, j])) * x[i][j] for i, j in pairs))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 10.0
    solver.parameters.num_workers = 4
    found = []
    for _ in range(top):
        status = solver.solve(model)
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if status == cp_model.INFEASIBLE and found:
                break  # every combination has been listed
            raise RuntimeError(f"No timetable found ({solver.status_name(status)})")
        pick = tuple(next(j for j in range(n_options) if solver.value(row[j])) for row in x)
        found.append(pick)
        model.add(sum(x[i][j] for i, j in enumerate(pick)) <= n_lines - 1)
    return found


def suggest_headways(run: Run, top: int = 3) -> dict:
    """Headways per bus line using no more buses than today."""
    city, tr = run.model.city, run.model.transit
    boarding, load = line_demand(run)
    cycle = vehicles_needed(run)
    buses = [i for i, line in enumerate(city.lines) if line.mode == "bus"]
    options = np.array(CHOICES_MIN, dtype=float)
    cost = np.zeros((len(buses), len(options)))
    vehicles = np.zeros_like(cost, dtype=np.int64)
    fleet = 0
    for row, i in enumerate(buses):
        line = city.lines[i]
        fleet += math.ceil(cycle[line.id] / (line.headway / 60.0) - 1e-9)
        vehicles[row] = np.ceil(cycle[line.id] / options - 1e-9)
        busiest = np.max(
            [load[a : b + 1].max(axis=0) for k, a, b in tr.directions if k == i], axis=0)
        for col, h in enumerate(options):
            left = np.maximum(busiest - line.capacity * 60.0 / h, 0.0).sum()
            cost[row, col] = boarding[i].sum() * h / 2 + left * h  # left behind: wait again
    plans = []
    for pick in allocate(cost, vehicles, fleet, top):
        plans.append({
            "headways_min": {city.lines[i].id: float(options[j])
                             for i, j in zip(buses, pick, strict=True)},
            "buses": int(vehicles[np.arange(len(buses)), list(pick)].sum()),
        })
    return {"fleet": fleet, "plans": plans}

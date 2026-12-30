"""Where should new service centres go? A p-median problem, solved exactly.

The optimiser assumes today's travel times. Its best few answers are meant to be simulated,
because the simulation also knows how people and traffic respond.
"""

from __future__ import annotations

import numpy as np
from ortools.linear_solver import pywraplp

from ..analysis.experiments import Run
from ..analysis.metrics import transit_minutes
from ..city.population import SERVICE
from ..simulation.routing import BIN, drive_trees


def visit_minutes(run: Run, hour: int = 10) -> tuple[np.ndarray, np.ndarray]:
    """(visitors per home node, expected minutes from every node to every node)."""
    model, plans = run.model, run.learned.plans
    pop, n = model.pop, model.city.n_nodes
    visitors = pop.leg_person[pop.leg_purpose == SERVICE]
    weight = np.bincount(pop.home[visitors], minlength=n).astype(float)
    drivers = np.bincount(pop.home[visitors], pop.has_car[visitors], minlength=n)
    share = np.divide(drivers, weight, out=np.zeros(n), where=weight > 0)[:, None]
    public = transit_minutes(model, plans, hour)
    ptr, adj = model.drive_adj
    start = np.full(n, hour * 3600.0 + BIN / 2)
    arrival, _ = drive_trees(ptr, adj, model.city.link_to, plans.link_time, np.arange(n), start)
    car = (arrival - start[:, None]) / 60.0 + 3.0
    return weight, share * np.minimum(car, public) + (1 - share) * public


def p_median(weight: np.ndarray, minutes: np.ndarray, existing: np.ndarray, k: int,
             candidates: np.ndarray, top: int = 3, time_limit_s: float = 60.0) -> list[dict]:
    """The `top` best sets of `k` new sites, best first.

    Only improvements over the existing centres need variables, which keeps the model small.
    """
    solver = pywraplp.Solver.CreateSolver("HIGHS")
    solver.SetTimeLimit(int(time_limit_s * 1000))
    current = minutes[:, existing].min(axis=1)
    opened = {int(j): solver.BoolVar(f"open_{j}") for j in candidates}
    solver.Add(sum(opened.values()) == k)
    gain = solver.Objective()
    gain.SetMaximization()
    for i in np.flatnonzero(weight):
        used = []
        for j, is_open in opened.items():
            saved = weight[i] * (current[i] - minutes[i, j])
            if saved > 1e-9:
                x = solver.NumVar(0, 1, "")
                solver.Add(x <= is_open)
                gain.SetCoefficient(x, float(saved))
                used.append(x)
        if used:
            solver.Add(sum(used) <= 1)
    found = []
    for _ in range(top):
        status = solver.Solve()
        if status not in (pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE):
            if status == pywraplp.Solver.INFEASIBLE and found:
                break  # every combination has been listed
            raise RuntimeError(f"No sites found for k={k} (solver status {status})")
        sites = tuple(j for j, v in opened.items() if v.solution_value() > 0.5)
        best = np.minimum(current, minutes[:, list(sites)].min(axis=1))
        reached = weight > 0
        found.append({
            "sites": sites,
            "mean_minutes": float(np.average(best, weights=weight)),
            "worst_minutes": float(best[reached].max()),
            "proven_optimal": status == pywraplp.Solver.OPTIMAL,
        })
        solver.Add(sum(opened[j] for j in sites) <= k - 1)  # look for a different answer
    return found


def suggest_centres(run: Run, k: int = 1, top: int = 3) -> list[dict]:
    city = run.model.city
    weight, minutes = visit_minutes(run)
    taken = city.service_centers
    buildable = np.flatnonzero((city.residential > 0) & (city.jobs > 0))
    return p_median(weight, minutes, taken, k, np.setdiff1d(buildable, taken), top)

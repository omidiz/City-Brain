"""Run scenarios against the baseline, fairly and repeatedly.

Both arms of a comparison start from the same converged baseline, face the same random draws
and adapt for the same number of days. Repeating this for several synthetic populations shows
how much of a difference is noise.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import lru_cache
from multiprocessing import get_context

import numpy as np
from scipy import stats

from ..city.network import City, synthetic_city
from ..city.population import Population, synthesize
from ..scenario import Scenario
from ..simulation.learning import Learned, Model, learn
from .metrics import Outcome, compare, measure

N_PERSONS, PEOPLE = 20_000, 100_000
WARMUP_DAYS, ADAPT_DAYS = 40, 30
ADAPT_SHARE = 0.3


@dataclass
class Run:
    model: Model
    learned: Learned
    outcome: Outcome


@lru_cache(maxsize=2)
def city_and_people(seed: int, n_persons: int = N_PERSONS) -> tuple[City, Population]:
    city = synthetic_city()  # the city is fixed; only its residents are redrawn
    return city, synthesize(city, n_persons, seed)


@lru_cache(maxsize=2)
def converged_baseline(seed: int, n_persons: int = N_PERSONS) -> tuple[Model, Learned]:
    model = Model(*city_and_people(seed, n_persons), people_per_agent=PEOPLE / n_persons, seed=seed)
    return model, learn(model, model.fresh_plans(), WARMUP_DAYS)


def run_scenario(scenario: Scenario, seed: int = 0, n_persons: int = N_PERSONS,
                 progress: Callable[[int, float], None] | None = None, stream: int = 1) -> Run:
    """Let people adapt from the settled baseline to a scenario.

    `stream` selects the random draws. Comparisons use the same stream on both sides; a placebo
    differs in nothing else.
    """
    _, base = converged_baseline(seed, n_persons)
    city, pop = city_and_people(seed, n_persons)
    model = Model(city, pop, scenario, people_per_agent=PEOPLE / n_persons, seed=seed)
    learned = learn(model, model.adapt_plans(base.plans), ADAPT_DAYS, ADAPT_SHARE, stream=stream,
                    progress=progress)
    return Run(model, learned, measure(model, learned))


@lru_cache(maxsize=2)
def baseline_run(seed: int = 0, n_persons: int = N_PERSONS) -> Run:
    return run_scenario(Scenario(), seed, n_persons)


def _one_seed(job: tuple[int, tuple[Scenario, ...], int]) -> tuple[dict, list[dict]]:
    seed, scenarios, n_persons = job
    base = baseline_run(seed, n_persons)
    changes = []
    for scenario in scenarios:
        run = run_scenario(scenario, seed, n_persons)
        changes.append(compare(run.model, base.outcome, run.outcome))
    return base.outcome.scalars, changes


def run_parallel(work: Callable, jobs: list, workers: int | None = None) -> list:
    """Run jobs in separate processes, one Numba thread each so they do not fight over cores."""
    workers = min(workers or os.cpu_count() or 1, len(jobs))
    before = os.environ.get("NUMBA_NUM_THREADS")
    os.environ["NUMBA_NUM_THREADS"] = "1"
    try:
        with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
            return list(pool.map(work, jobs))
    finally:
        if before is None:
            del os.environ["NUMBA_NUM_THREADS"]
        else:
            os.environ["NUMBA_NUM_THREADS"] = before


def interval(values: list[float]) -> dict[str, float]:
    """Mean and 95% confidence interval across populations (Student t)."""
    x = np.asarray(values, dtype=float)
    half = 0.0
    if len(x) > 1 and x.std() > 0:
        half = float(stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x)))
    return {"mean": float(x.mean()), "low": float(x.mean() - half), "high": float(x.mean() + half)}


def replicate(scenarios: list[Scenario], seeds: Iterable[int], n_persons: int = N_PERSONS,
              workers: int | None = None) -> tuple[dict, list[dict]]:
    """Compare each scenario with the baseline for several populations.

    Returns intervals for the baseline values and, per scenario, for the changes.
    """
    seeds = list(seeds)
    # Two jobs per seed: each repeats the baseline, but the cores stay evenly loaded.
    halves = [tuple(scenarios[0::2]), tuple(scenarios[1::2])]
    jobs = [(seed, half, n_persons) for half in halves if half for seed in seeds]
    results = run_parallel(_one_seed, jobs, workers)
    base = {k: interval([r[0][k] for r in results[: len(seeds)]]) for k in results[0][0]}
    out = []
    for i in range(len(scenarios)):
        half = results[(i % 2) * len(seeds) :][: len(seeds)]
        parts = [r[1][i // 2] for r in half]
        out.append({
            "scalars": {k: interval([p["scalars"][k] for p in parts])
                        for k in parts[0]["scalars"]},
            "homes_better": interval([p["homes_better"] for p in parts]),
            "homes_worse": interval([p["homes_worse"] for p in parts]),
            "by_income": [interval(list(v))
                          for v in zip(*(p["by_income"] for p in parts), strict=True)],
            "by_district": [interval(list(v))
                            for v in zip(*(p["by_district"] for p in parts), strict=True)],
        })
    return base, out

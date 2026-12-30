"""How much would we report if nothing had changed?

A placebo compares the baseline with itself under different random draws. Any way of reading the
results that finds an effect there is finding noise. A real scenario is read the same ways for
contrast.
"""

from __future__ import annotations

import numpy as np

from ..scenario import Scenario
from .experiments import N_PERSONS, Run, baseline_run, interval, run_parallel, run_scenario
from .metrics import compare

NOTICEABLE = 1.0  # minutes per day
CONTRAST = Scenario(service_centers=(140,))  # the study's best site for a service centre


def readings(base: Run, other: Run) -> dict[str, float]:
    """The same comparison read three ways: by person, by home location and on average."""
    change = other.outcome.person_cost - base.outcome.person_cost
    summary = compare(other.model, base.outcome, other.outcome)
    return {
        "people_better": float(np.mean(change < -NOTICEABLE)),
        "people_worse": float(np.mean(change > NOTICEABLE)),
        "areas_better": summary["homes_better"],
        "areas_worse": summary["homes_worse"],
        "average_change": summary["scalars"]["person_cost"],
    }


def _one_seed(job: tuple[int, int]) -> dict[str, dict[str, float]]:
    seed, n_persons = job
    base = baseline_run(seed, n_persons)
    return {
        "placebo": readings(base, run_scenario(Scenario(), seed, n_persons, stream=2)),
        "scenario": readings(base, run_scenario(CONTRAST, seed, n_persons)),
    }


def run_placebo(seeds: int = 5, n_persons: int = N_PERSONS) -> dict:
    results = run_parallel(_one_seed, [(seed, n_persons) for seed in range(1, seeds + 1)])
    arms = {
        arm: {k: interval([r[arm][k] for r in results]) for k in results[0][arm]}
        for arm in ("placebo", "scenario")
    }
    return {"seeds": seeds, "contrast": CONTRAST.model_dump(), **arms}

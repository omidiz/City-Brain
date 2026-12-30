"""What people prefer. All costs are in minutes of in-vehicle time.

Every parameter here is an assumption, not an estimate from survey data. Taste differences
are drawn once per tour and mode and then frozen, so choosing the cheapest option reproduces
a logit model while two scenarios can be compared person by person.
"""

from __future__ import annotations

import numpy as np

from ..city.population import Population

VALUE_OF_TIME = np.array([0.12, 0.20, 0.34])  # money per minute, by income group
CAR_COST_PER_KM = 0.20
TRANSIT_FARE = 0.5
CAR_ACCESS_MIN = 3.0
MODE_CONSTANT = np.array([0.0, 3.0, 3.0])  # walk, car, transit; per leg
TASTE_SCALE = 8.0  # Gumbel scale, minutes per tour
WALK_WEIGHT = 2.0
TRANSIT_MIN_AGE = 8
N_CHOICES = 3


def tastes(pop: Population, seed: int) -> np.ndarray:
    """Frozen idiosyncratic cost of each mode for each tour."""
    rng = np.random.default_rng([seed, 303])
    return -rng.gumbel(0.0, TASTE_SCALE, (pop.n_tours, N_CHOICES))


def walk_cost(walk_s: np.ndarray) -> np.ndarray:
    return MODE_CONSTANT[0] + WALK_WEIGHT * walk_s / 60.0


def car_cost(drive_s, km, parking, vot) -> np.ndarray:
    money = CAR_COST_PER_KM * km + parking
    return MODE_CONSTANT[1] + CAR_ACCESS_MIN + drive_s / 60.0 + money / vot


def transit_cost(weighted_s, rides, vot) -> np.ndarray:
    return MODE_CONSTANT[2] + weighted_s / 60.0 + TRANSIT_FARE * (np.asarray(rides) > 0) / vot

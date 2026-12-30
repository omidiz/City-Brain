"""Synthetic residents and what they want to do today.

People live in households. Each person has zero or more *tours*: chains of legs that start
and end at home. A leg departs either so as to reach its destination by `target` or when the
previous activity ends. Young children are escorted, which is what couples school hours to
car traffic.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from .network import City
from .scenario import Scenario

HOUR = 3600.0
SCHOOL_START, SCHOOL_END = 8.0 * HOUR, 14.5 * HOUR
WORK, SCHOOL, ESCORT, SHOP, SERVICE, LEISURE, HOME = range(7)
PURPOSES = ("work", "school", "escort", "shop", "service", "leisure", "home")
ESCORT_AGE = 12


@dataclass(frozen=True)
class Population:
    # persons
    home: np.ndarray
    income: np.ndarray  # 0 low, 1 middle, 2 high
    age: np.ndarray
    has_car: np.ndarray
    # tours
    tour_person: np.ndarray
    # legs, contiguous and ordered within a person
    leg_person: np.ndarray
    leg_tour: np.ndarray  # -1 for escorted legs, which copy their leader
    leg_from: np.ndarray
    leg_to: np.ndarray
    leg_purpose: np.ndarray
    leg_target: np.ndarray  # desired arrival time, or -1
    leg_end: np.ndarray  # earliest departure when there is no target, or -1
    leg_min_stay: np.ndarray  # minimum time spent before this leg starts
    leg_leader: np.ndarray  # leg this one rides along with, or -1
    leg_party: np.ndarray  # people travelling, for transit capacity
    leg_school: np.ndarray  # bool: timing moves with the school day

    @property
    def n_persons(self) -> int:
        return len(self.home)

    @property
    def n_legs(self) -> int:
        return len(self.leg_person)

    @property
    def n_tours(self) -> int:
        return len(self.tour_person)

    def apply(self, scenario: Scenario, city: City) -> Population:
        """Demand-side effect of a scenario. `city` already has the scenario applied."""
        pop = self
        if scenario.school_shift_min:
            shift = 60.0 * scenario.school_shift_min * self.leg_school
            pop = replace(
                pop,
                leg_target=np.where(self.leg_target >= 0, self.leg_target + shift, -1.0),
                leg_end=np.where(self.leg_end >= 0, self.leg_end + shift, -1.0),
            )
        if scenario.service_centers:
            nearest = nearest_of(city, city.service_centers)
            to, frm = pop.leg_to.copy(), pop.leg_from.copy()
            at_service = np.flatnonzero(pop.leg_purpose == SERVICE)
            to[at_service] = nearest[pop.home[pop.leg_person[at_service]]]
            frm[at_service + 1] = to[at_service]  # a service visit is always followed by a leg
            pop = replace(pop, leg_to=to, leg_from=frm)
        return pop


def nearest_of(city: City, places: np.ndarray) -> np.ndarray:
    """Nearest place to every node, by street distance."""
    from .routing import walk_distances

    return places[np.argmin(walk_distances(city)[:, places], axis=1)]


def synthesize(city: City, n_persons: int = 20_000, seed: int = 0) -> Population:
    rng = np.random.default_rng([seed, 202])
    p_home = city.residential / city.residential.sum()
    p_jobs = city.jobs / city.jobs.sum()
    xy = city.node_xy
    nearest_school = nearest_of(city, city.schools)
    nearest_service = nearest_of(city, city.service_centers)

    # Gravity-style destination choice, one distribution per home node.
    dist = np.hypot(*(xy[:, None] - xy[None]).transpose(2, 0, 1))
    work_cdf = np.cumsum(p_jobs * np.exp(-dist / 6000.0), axis=1)
    work_cdf /= work_cdf[:, -1:]
    shop_cdf = np.cumsum(np.exp(-dist[:, city.shops] / 1200.0), axis=1)
    shop_cdf /= shop_cdf[:, -1:]

    home, income, age, has_car = [], [], [], []
    tour_person: list[int] = []
    legs: list[list[float]] = []

    def new_tour(person: int) -> int:
        tour_person.append(person)
        return len(tour_person) - 1

    def leg(person, tour, a, b, purpose, target=-1.0, end=-1.0, stay=0.0, leader=-1, school=False):
        legs.append([person, tour, a, b, purpose, target, end, stay, leader, 1, school])
        return len(legs) - 1

    def pick(cdf_row: np.ndarray) -> int:
        return min(int(np.searchsorted(cdf_row, rng.random())), len(cdf_row) - 1)

    while len(home) < n_persons:
        node = int(rng.choice(city.n_nodes, p=p_home))
        n_adults = 1 if rng.random() < 0.3 else 2
        n_kids = int(rng.choice([0, 1, 2, 3], p=[0.45, 0.27, 0.21, 0.07])) if n_adults == 2 else (
            1 if rng.random() < 0.15 else 0
        )
        level = city.income_bias[node] + rng.normal(0, 0.8)
        inc = 0 if level < -0.4 else (1 if level < 0.4 else 2)
        cars = int(rng.choice(3, p=[(0.45, 0.5, 0.05), (0.2, 0.6, 0.2), (0.08, 0.52, 0.4)][inc]))

        first = len(home)
        adult_age = rng.integers(22, 80, n_adults)
        works = (adult_age < 65) & (rng.random(n_adults) < 0.76)
        order = np.argsort(~works, kind="stable")
        car_of = np.zeros(n_adults, dtype=bool)
        car_of[order[:cars]] = True
        kid_age = rng.integers(3, 18, n_kids)
        home += [node] * (n_adults + n_kids)
        income += [inc] * (n_adults + n_kids)
        age += [*adult_age, *kid_age]
        has_car += [*car_of, *[False] * n_kids]

        pupils = [k for k in range(n_kids) if kid_age[k] >= 6]
        escorted = [k for k in pupils if kid_age[k] < ESCORT_AGE]
        idle = [a for a in range(n_adults) if not works[a]]
        # A non-working adult escorts if there is one, otherwise a worker on the way to work.
        escort = (idle[0] if idle else int(rng.integers(n_adults))) if escorted else -1
        school = int(nearest_school[node])
        drop_leg = pick_leg = -1
        drop_at = SCHOOL_START - rng.uniform(3, 12) * 60

        for a in range(n_adults):
            p = first + a
            if works[a]:
                t = new_tour(p)
                start = np.clip(rng.normal(8.4, 0.75), 6.0, 11.0) * HOUR
                office = pick(work_cdf[node])
                if a == escort:
                    drop_leg = leg(p, t, node, school, ESCORT, target=drop_at, school=True)
                    leg(p, t, school, office, WORK, stay=180.0)
                else:
                    leg(p, t, node, office, WORK, target=start)
                stop_at = start + np.clip(rng.normal(8.6, 0.8), 4, 11) * HOUR
                u = rng.random()
                if u < 0.25:
                    shop = int(city.shops[pick(shop_cdf[node])])
                    leg(p, t, office, shop, SHOP, end=stop_at)
                    leg(p, t, shop, node, HOME, stay=rng.uniform(15, 45) * 60)
                elif u < 0.30:
                    centre = int(nearest_service[node])
                    leg(p, t, office, centre, SERVICE, end=stop_at)
                    leg(p, t, centre, node, HOME, stay=rng.uniform(15, 40) * 60)
                else:
                    leg(p, t, office, node, HOME, end=stop_at)
                if rng.random() < 0.15:
                    t = new_tour(p)
                    fun = int(city.shops[pick(shop_cdf[node])])
                    leg(p, t, node, fun, LEISURE, end=rng.uniform(19, 20.5) * HOUR, stay=1200.0)
                    leg(p, t, fun, node, HOME, stay=rng.uniform(1, 2.2) * HOUR)
            else:
                if a == escort:
                    t = new_tour(p)
                    drop_leg = leg(p, t, node, school, ESCORT, target=drop_at, school=True)
                    leg(p, t, school, node, HOME, stay=180.0)
                if rng.random() < 0.75:
                    t = new_tour(p)
                    leave = rng.uniform(9.3, 12.0) * HOUR
                    if rng.random() < 0.3:
                        place, why = int(nearest_service[node]), SERVICE
                    else:
                        place, why = int(city.shops[pick(shop_cdf[node])]), SHOP
                    leg(p, t, node, place, why, end=leave, stay=600.0)
                    leg(p, t, place, node, HOME, stay=rng.uniform(20, 75) * 60)
                if a == escort:
                    t = new_tour(p)
                    leg(p, t, node, school, ESCORT, target=SCHOOL_END, stay=300.0, school=True)
                    pick_leg = leg(p, t, school, node, HOME, end=SCHOOL_END + 120, stay=120.0,
                                   school=True)
        for k in pupils:
            p = first + n_adults + k
            leaves = SCHOOL_END + rng.uniform(0, 10) * 60
            if k in escorted:
                leg(p, -1, node, school, SCHOOL, leader=drop_leg, school=True)
                legs[drop_leg][9] += 1
                if pick_leg >= 0:
                    leg(p, -1, school, node, HOME, leader=pick_leg, school=True)
                    legs[pick_leg][9] += 1
                else:  # nobody free to collect the child: walks or takes the bus home
                    leg(p, new_tour(p), school, node, HOME, end=leaves, school=True)
            else:
                t = new_tour(p)
                target = SCHOOL_START - rng.uniform(3, 15) * 60
                leg(p, t, node, school, SCHOOL, target=target, school=True)
                leg(p, t, school, node, HOME, end=leaves, school=True)

    table = np.array(legs, dtype=float)
    ints = table[:, [0, 1, 2, 3, 4, 8, 9]].astype(np.int64).T
    return Population(
        home=np.array(home, dtype=np.int64),
        income=np.array(income, dtype=np.int64),
        age=np.array(age, dtype=np.int64),
        has_car=np.array(has_car, dtype=bool),
        tour_person=np.array(tour_person, dtype=np.int64),
        leg_person=ints[0],
        leg_tour=ints[1],
        leg_from=ints[2],
        leg_to=ints[3],
        leg_purpose=ints[4],
        leg_target=table[:, 5],
        leg_end=table[:, 6],
        leg_min_stay=table[:, 7],
        leg_leader=ints[5],
        leg_party=ints[6],
        leg_school=table[:, 10].astype(bool),
    )

"""Tiny hand-made cities with known answers."""

import numpy as np

from citybrain.city.network import City, Line
from citybrain.city.population import WORK, Population


def tiny_city(xy, roads, lines=()):
    """roads: (from, to, length m, speed m/s, capacity veh/s), one direction each."""
    a, b, length, speed, cap = (np.array(v) for v in zip(*roads, strict=True))
    n, m = len(xy), len(roads)
    return City(
        node_xy=np.array(xy, dtype=float),
        node_district=np.zeros(n, dtype=np.int64),
        district_names=(("Town", "شهر"),),
        link_from=a.astype(np.int64),
        link_to=b.astype(np.int64),
        link_length=length.astype(float),
        link_speed=speed.astype(float),
        link_capacity=cap.astype(float),
        link_lanes=np.full(m, 50.0),  # ample room, so queues do not spill back
        link_class=np.zeros(m, dtype=np.int64),
        link_road=np.arange(m),
        link_open=np.ones(m, dtype=bool),
        residential=np.ones(n),
        jobs=np.ones(n),
        parking_cost=np.zeros(n),
        income_bias=np.zeros(n),
        schools=np.array([0]),
        shops=np.array([0]),
        service_centers=np.array([0]),
        lines=lines or (Line("M1", "metro", (0, n - 1), 600.0, 1000),),
        river=np.zeros((2, 2)),
    )


def commuters(origin, dest, departures, has_car=True):
    """One person per departure time, each making a single one-way trip."""
    n = len(departures)
    ids, zero = np.arange(n), np.zeros(n)
    return Population(
        home=np.full(n, origin),
        income=np.ones(n, dtype=np.int64),
        age=np.full(n, 40),
        has_car=np.full(n, has_car),
        tour_person=ids,
        leg_person=ids,
        leg_tour=ids,
        leg_from=np.full(n, origin),
        leg_to=np.full(n, dest),
        leg_purpose=np.full(n, WORK),
        leg_target=np.full(n, -1.0),
        leg_end=np.array(departures, dtype=float),
        leg_min_stay=zero,
        leg_leader=np.full(n, -1),
        leg_party=np.ones(n, dtype=np.int64),
        leg_school=np.zeros(n, dtype=bool),
    )

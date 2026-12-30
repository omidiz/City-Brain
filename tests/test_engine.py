"""The engine against cases that can be worked out by hand."""

import networkx as nx
import numpy as np
import pytest
from helpers import commuters, tiny_city

from citybrain.city.network import Line, synthetic_city
from citybrain.simulation import routing
from citybrain.simulation.engine import CAR, TRANSIT
from citybrain.simulation.learning import Model, learn


def drive_everyone(model):
    """Plans in which everybody takes the car on the free-flow shortest path."""
    model.allowed[:, [0, 2]] = False
    return model.fresh_plans()


def test_free_flow_trip_takes_free_flow_time():
    city = tiny_city([(0, 0), (1000, 0), (2000, 0)],
                     [(0, 1, 1000, 10, 1), (1, 2, 1000, 10, 1), (2, 0, 2000, 10, 1)])
    model = Model(city, commuters(0, 2, [30000]), people_per_agent=1)
    day = model.simulate(drive_everyone(model))
    assert day.arrival[0] - day.departure[0] == model.free_time[:2].sum()


def test_bottleneck_delay_matches_deterministic_queueing():
    """Arrivals at rate a through capacity c: the mean delay is (n - 1) / 2 * (1/c - 1/a)."""
    n, arrive, serve = 400, 0.5, 0.2
    city = tiny_city([(0, 0), (1000, 0), (2000, 0)],
                     [(0, 1, 1000, 10, 5), (1, 2, 1000, 10, serve), (2, 0, 2000, 10, 1)])
    model = Model(city, commuters(0, 2, 30000 + np.arange(n) / arrive), people_per_agent=1)
    day = model.simulate(drive_everyone(model))
    delay = (day.arrival - day.departure - model.free_time[:2].sum()).mean()
    assert delay == pytest.approx((n - 1) / 2 * (1 / serve - 1 / arrive), rel=0.01)


def test_two_routes_reach_equal_travel_times():
    """Wardrop: with learning, both used routes end up equally fast.

    The queue drifts slowly from day to day, so this averages over twenty days.
    """
    n = 1200
    city = tiny_city(
        [(0, 0), (3000, 1000), (3000, -1500), (6000, 0)],
        [(0, 1, 3000, 15, 5), (1, 3, 3000, 15, 0.25), (0, 2, 4500, 15, 5), (2, 3, 4500, 15, 0.25),
         (3, 0, 6000, 15, 5)])
    pop = commuters(0, 3, 30000 + np.arange(n) / 0.4)
    model = Model(city, pop, people_per_agent=1)
    result = learn(model, drive_everyone(model), 100, keep=20)
    short, long = [], []
    for plans, day in zip(result.day_plans, result.days, strict=True):
        minutes = (day.arrival - day.departure) / 60
        via_1 = plans.routes[:, 0] == 0
        late = pop.leg_end > 30600  # once the short route is congested enough to matter
        short.append(minutes[via_1 & late].mean())
        long.append(minutes[~via_1 & late].mean())
    assert np.mean(short) == pytest.approx(np.mean(long), rel=0.03)
    assert 0.4 < np.mean(plans.routes[:, 0] == 0) < 0.8


def test_full_vehicles_leave_people_behind():
    line = Line("M1", "metro", (0, 1), 600.0, 10)
    city = tiny_city([(0, 0), (6000, 0)], [(0, 1, 6000, 10, 1), (1, 0, 6000, 10, 1)], (line,))
    model = Model(city, commuters(0, 1, [30001] * 25, has_car=False), people_per_agent=1)
    model.allowed[:, 0] = False
    plans = model.fresh_plans()
    day = model.simulate(plans)
    assert (plans.tour_mode == TRANSIT).all()
    trains = np.sort(np.unique(day.arrival, return_counts=True)[1])
    assert trains.tolist() == [5, 10, 10]
    assert day.denied == 15 + 5
    assert day.peak_load[0] == 10


def test_drive_tree_matches_networkx():
    city = synthetic_city()
    free = routing.free_flow_times(city)
    table = np.repeat(free[:, None], routing.N_BINS, axis=1)
    ptr, adj = routing.out_links(city, only_open=True)
    origins = np.array([0, 77, 200])
    arrival, via = routing.drive_trees(ptr, adj, city.link_to, table, origins, np.zeros(3))
    graph = nx.DiGraph()
    for i in range(city.n_links):
        graph.add_edge(int(city.link_from[i]), int(city.link_to[i]), w=free[i])
    for k, o in enumerate(origins):
        truth = nx.single_source_dijkstra_path_length(graph, int(o), weight="w")
        assert arrival[k] == pytest.approx([truth[v] for v in range(city.n_nodes)])
    dest = np.array([255, 3, 9])
    routes, length = routing.extract_routes(via, city.link_from, np.arange(3), origins, dest)
    times = routing.route_times(routes, length, np.zeros(3), table)
    assert times == pytest.approx(arrival[np.arange(3), dest])


def test_cars_are_conserved_on_every_link():
    city = synthetic_city()
    pop = commuters(200, 20, 30000 + np.arange(500))
    model = Model(city, pop, people_per_agent=5)
    plans = drive_everyone(model)
    day = model.simulate(plans)
    assert (model.leg_modes(plans) == CAR).all() and (day.arrival > day.departure).all()
    used = plans.routes[plans.routes >= 0]
    expected = np.bincount(used, minlength=city.n_links)
    assert np.array_equal(day.link_count.sum(axis=1), expected)
    assert np.array_equal(day.link_flow.sum(axis=1), expected)

import networkx as nx
import numpy as np
import pytest

from citybrain.city.network import BRIDGE, ScenarioError, insert_station, synthetic_city
from citybrain.city.population import ESCORT, HOME, SCHOOL, SERVICE, synthesize
from citybrain.scenario import Scenario


@pytest.fixture(scope="module")
def city():
    return synthetic_city()


@pytest.fixture(scope="module")
def pop(city):
    return synthesize(city, 5000, seed=3)


def test_city_is_connected_and_survives_any_single_closure(city):
    assert nx.is_strongly_connected(city.drive_graph())
    for road in range(city.n_roads):
        city.apply(Scenario(closed_roads=(road,)))  # raises if the city falls apart


def test_only_bridges_cross_the_river(city):
    side = city.node_xy[:, 0] > city.river[:, 0].mean()
    crossing = side[city.link_from] != side[city.link_to]
    assert (city.link_class[crossing] == BRIDGE).all() and crossing.sum() == 6


def test_cutting_the_city_in_two_is_refused(city):
    bridges = np.unique(city.link_road[city.link_class == BRIDGE])
    with pytest.raises(ScenarioError, match="cut"):
        city.apply(Scenario(closed_roads=tuple(int(b) for b in bridges)))


@pytest.mark.parametrize("scenario", [
    Scenario(closed_roads=(10**6,)), Scenario(new_stations=(10**6,)),
    Scenario(headways_min={"nope": 5}), Scenario(headways_min={"B1": 0.1}),
])
def test_nonsense_scenarios_are_refused(city, scenario):
    with pytest.raises(ScenarioError):
        city.apply(scenario)


def test_station_goes_where_it_adds_least_track():
    xy = np.array([[0, 0], [1000, 0], [2000, 0], [1500, 100], [2900, 0]], dtype=float)
    assert insert_station(xy, (0, 1, 2), 3) == (0, 1, 3, 2)
    assert insert_station(xy, (0, 1, 2), 4) == (0, 1, 2, 4)
    with pytest.raises(ScenarioError):
        insert_station(xy, (0, 1, 2), 1)


def test_same_seed_same_people(city):
    a, b, c = (synthesize(city, 2000, seed=s) for s in (1, 1, 2))
    assert all(np.array_equal(getattr(a, k), getattr(b, k)) for k in vars(a))
    assert not np.array_equal(a.home[:1000], c.home[:1000])


def test_plans_are_continuous_and_end_at_home(pop):
    for p in range(500):
        legs = np.flatnonzero(pop.leg_person == p)
        if len(legs) == 0:
            continue
        assert np.array_equal(legs, np.arange(legs[0], legs[-1] + 1))
        assert pop.leg_from[legs[0]] == pop.home[p] == pop.leg_to[legs[-1]]
        assert np.array_equal(pop.leg_to[legs[:-1]], pop.leg_from[legs[1:]])
        assert pop.leg_purpose[legs[-1]] == HOME


def test_escorted_children_follow_an_adult_of_their_household(pop):
    led = np.flatnonzero(pop.leg_leader >= 0)
    leader = pop.leg_leader[led]
    assert len(led) > 100
    assert np.array_equal(pop.leg_from[led], pop.leg_from[leader])
    assert np.array_equal(pop.leg_to[led], pop.leg_to[leader])
    assert (pop.age[pop.leg_person[leader]] >= 18).all()
    assert (pop.leg_party[leader] >= 2).all()
    assert set(np.unique(pop.leg_purpose[leader])) <= {ESCORT, HOME}


def test_school_shift_moves_school_trips_only(city, pop):
    s = Scenario(school_shift_min=30)
    moved = pop.apply(s, city)
    timed = pop.leg_target >= 0
    delta = (moved.leg_target - pop.leg_target)[timed]
    assert np.array_equal(delta, 1800.0 * pop.leg_school[timed])
    assert pop.leg_school[pop.leg_purpose == SCHOOL].all()


def test_new_service_centre_redirects_visits(city, pop):
    node = int(np.argmax(city.residential))
    s = Scenario(service_centers=(node,))
    moved = pop.apply(s, city.apply(s))
    visit = np.flatnonzero(pop.leg_purpose == SERVICE)
    assert (moved.leg_to[visit] == node).any()
    assert np.array_equal(moved.leg_to[visit], moved.leg_from[visit + 1])
    others = np.setdiff1d(np.arange(pop.n_legs), visit)
    assert np.array_equal(moved.leg_to[others], pop.leg_to[others])


def test_scenario_key_ignores_order():
    assert Scenario(closed_roads=(1, 2)).key() == Scenario(closed_roads=(2, 1)).key()
    assert Scenario(closed_roads=(1,)).key() != Scenario().key()

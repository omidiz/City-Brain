"""Day-to-day learning: simulate a day, let some people reconsider, repeat.

`Model` holds one city and population under one scenario. `Plans` holds what everybody
currently intends to do and what they have learned about travel times; it can be carried from
the baseline into a scenario so that people adapt from where they are.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from ..city.network import City, walk_distances
from ..city.population import ESCORT, HOME, Population
from ..scenario import Scenario
from . import choice, engine, routing, transit
from .engine import CAR, DAY_END, RIDE, TRANSIT, WALK, DayResult

SAFETY_MARGIN = 60.0  # s people allow on top of the expected travel time
WAIT_PRIOR = 3.0  # observations the timetable is worth when learning waiting times


@dataclass
class Plans:
    tour_mode: np.ndarray
    routes: np.ndarray
    route_len: np.ndarray
    board: np.ndarray
    alight: np.ndarray
    walks: np.ndarray
    rides: np.ndarray
    depart: np.ndarray  # planned earliest departure per leg
    link_time: np.ndarray  # learned, (link, bin)
    wait: np.ndarray  # learned, (boarding point, hour)
    last_departure: np.ndarray  # as experienced on the last simulated day
    line_signature: tuple  # which transit network `wait` refers to

    def copy(self) -> Plans:
        return Plans(
            **{k: v.copy() if isinstance(v, np.ndarray) else v for k, v in vars(self).items()}
        )


@dataclass
class Options:
    """Best alternative per leg and mode, and what each would cost."""

    leg_cost: np.ndarray  # (leg, 3) minutes
    leg_clock: np.ndarray  # (leg, 3) seconds
    routes: np.ndarray
    route_len: np.ndarray
    board: np.ndarray
    alight: np.ndarray
    walks: np.ndarray
    rides: np.ndarray


class Model:
    def __init__(self, city: City, pop: Population, scenario: Scenario | None = None,
                 people_per_agent: float = 5.0, seed: int = 0):
        scenario = scenario or Scenario()
        self.scenario = scenario
        self.city = city = city.apply(scenario)
        self.pop = pop = pop.apply(scenario, city)
        self.scale = 1.0 / people_per_agent
        self.seed = seed
        self.taste = choice.tastes(pop, seed)
        self.transit = transit.build_transit(city)
        self.free_time = routing.free_flow_times(city)
        self.capacity = city.link_capacity * self.scale
        self.storage = engine.link_storage(city.link_length, city.link_lanes, self.scale)
        self.walk_between = walk_distances(city) / routing.WALK_SPEED
        self.drive_adj = routing.out_links(city, only_open=True)
        self.walk_adj = routing.out_links(city, only_open=False)

        # Legs that move on their own; escorted ones copy their leader afterwards.
        self.own = np.flatnonzero(pop.leg_leader < 0)
        person = pop.leg_person[self.own]
        same = np.append(person[1:] == person[:-1], False)
        self.leg_next = np.full(pop.n_legs, -1, dtype=np.int64)
        self.leg_next[self.own[same]] = self.own[np.flatnonzero(same) + 1]
        self.first_leg = self.own[np.insert(person[1:] != person[:-1], 0, True)]

        self.leg_tour = pop.leg_tour[self.own]
        self.vot = choice.VALUE_OF_TIME[pop.income[pop.leg_person]]
        pays = (pop.leg_purpose != HOME) & (pop.leg_purpose != ESCORT)
        self.parking = np.where(pays, city.parking_cost[pop.leg_to], 0.0)
        self.walk_s = self.walk_between[pop.leg_from, pop.leg_to]
        tour_person = pop.tour_person
        self.allowed = np.stack(
            [
                np.ones(pop.n_tours, dtype=bool),
                pop.has_car[tour_person],
                pop.age[tour_person] >= choice.TRANSIT_MIN_AGE,
            ],
            axis=1,
        )
        self.can_drive = np.zeros(pop.n_legs, dtype=bool)
        self.can_drive[self.own] = pop.has_car[person]

    # ---- plans -------------------------------------------------------------------------

    def fresh_plans(self) -> Plans:
        """Plans of people who assume empty streets and an undisturbed timetable."""
        n, r = self.pop.n_legs, routing.MAX_RIDES
        plans = Plans(
            tour_mode=np.zeros(self.pop.n_tours, dtype=np.int64),
            routes=np.full((n, routing.MAX_ROUTE), -1, dtype=np.int32),
            route_len=np.zeros(n, dtype=np.int32),
            board=np.full((n, r), -1, dtype=np.int32),
            alight=np.full((n, r), -1, dtype=np.int32),
            walks=np.zeros((n, r + 1)),
            rides=np.zeros(n, dtype=np.int32),
            depart=np.where(self.pop.leg_target >= 0, self.pop.leg_target - 1200.0,
                            self.pop.leg_end),
            link_time=np.repeat(self.free_time[:, None], routing.N_BINS, axis=1),
            wait=self._timetable_wait(),
            last_departure=np.full(n, -1.0),
            line_signature=self._line_signature(),
        )
        options = self.options(plans)
        self._adopt(plans, options, np.ones(self.pop.n_persons, dtype=bool))
        return plans

    def adapt_plans(self, base: Plans) -> Plans:
        """Carry plans over from another scenario, repairing only what no longer works.

        Applied to the baseline as well, so that both arms of a comparison are treated alike.
        """
        plans = base.copy()
        signature = self._line_signature()
        fresh = self._timetable_wait()
        old_first, start = {}, 0
        for line_id, stops, headway in base.line_signature:
            old_first[line_id] = (start, stops, headway)
            start += 2 * len(stops)
        for i, (line_id, stops, headway) in enumerate(signature):
            if line_id in old_first and old_first[line_id][1:] == (stops, headway):
                first = self.transit.directions[2 * i][1]
                span = 2 * len(stops)
                at = old_first[line_id][0]
                fresh[first : first + span] = base.wait[at : at + span]
        plans.wait, plans.line_signature = fresh, signature
        # A closed street that reopens, or the reverse, starts from its free-flow time.
        closed = ~self.city.link_open
        plans.link_time[closed] = self.free_time[closed, None]
        plans.last_departure = np.where(
            self.pop.leg_target >= 0, -1.0, plans.last_departure
        )

        options = self.options(plans)
        mode = self.leg_modes(plans)
        self._adopt_legs(plans, options, np.flatnonzero(mode == TRANSIT), TRANSIT)
        cars = np.flatnonzero(mode == CAR)
        used = plans.routes[cars]
        broken = (closed[np.maximum(used, 0)] & (used >= 0)).any(axis=1)
        has_route = plans.route_len[cars] > 0
        start_at = self.city.link_from[used[:, 0]]
        end_at = self.city.link_to[used[np.arange(len(cars)), plans.route_len[cars] - 1]]
        moved = np.where(
            has_route,
            (start_at != self.pop.leg_from[cars]) | (end_at != self.pop.leg_to[cars]),
            self.pop.leg_from[cars] != self.pop.leg_to[cars],
        )
        self._adopt_legs(plans, options, cars[broken | moved], CAR)
        self._plan_departures(plans, options, np.arange(self.pop.n_legs))

        # Some may find their mode unusable now (no route, or too many transfers): they rethink.
        bad = ((mode == TRANSIT) & (plans.rides < 0)) | ((mode == CAR) & (plans.route_len < 0))
        if bad.any():
            stuck = np.zeros(self.pop.n_persons, dtype=bool)
            stuck[self.pop.leg_person[bad]] = True
            self._adopt(plans, options, stuck)
        return plans

    def leg_modes(self, plans: Plans) -> np.ndarray:
        mode = np.full(self.pop.n_legs, RIDE, dtype=np.int64)
        mode[self.own] = plans.tour_mode[self.leg_tour]
        return mode

    def _line_signature(self) -> tuple:
        return tuple((line.id, line.stops, line.headway) for line in self.city.lines)

    def _timetable_wait(self) -> np.ndarray:
        half = self.transit.headway[self.transit.bp_line] / 2
        return np.repeat(half[:, None], transit.N_HOURS, axis=1)

    # ---- one iteration -----------------------------------------------------------------

    def simulate(self, plans: Plans) -> DayResult:
        tr, mode = self.transit, self.leg_modes(plans)
        if (plans.rides[mode == TRANSIT] < 0).any() or (plans.route_len[mode == CAR] < 0).any():
            raise RuntimeError("Somebody plans to travel without a usable route")
        runs = transit.schedule_runs(tr, self.city, plans.link_time)
        out = DayResult(*engine.run_day(
            self.first_leg, self.leg_next, mode, plans.depart,
            self.pop.leg_min_stay, self.pop.leg_party, self.walk_s,
            plans.routes, plans.route_len, plans.board, plans.alight, plans.walks, plans.rides,
            self.free_time, self.capacity, self.storage,
            runs.time, runs.run, runs.bp, runs.run_line,
            np.maximum(np.round(tr.capacity * self.scale), 1.0), tr.n_bp, tr.bp_line,
        ))  # fmt: skip
        led = np.flatnonzero(self.pop.leg_leader >= 0)
        leader = self.pop.leg_leader[led]
        for values in (out.departure, out.arrival, out.waiting, out.in_vehicle):
            values[led] = values[leader]
        return out

    def learn(self, plans: Plans, day: DayResult, weight: float = 0.5) -> None:
        """Blend what was experienced today into the learned travel and waiting times."""
        seen = day.link_count > 0
        today = np.where(seen, day.link_time_sum / np.maximum(day.link_count, 1),
                         self.free_time[:, None])
        plans.link_time += weight * (today - plans.link_time)
        prior = self._timetable_wait()
        wait = (day.wait_sum + WAIT_PRIOR * prior) / (day.wait_count + WAIT_PRIOR)
        plans.wait += weight * (wait - plans.wait)
        plans.last_departure = day.departure.astype(float)

    def _start_estimate(self, plans: Plans) -> np.ndarray:
        guess = np.where(plans.last_departure >= 0, plans.last_departure, plans.depart)
        return np.clip(guess, 0, DAY_END - 1)

    def options(self, plans: Plans) -> Options:
        """Best route, best itinerary and their costs for every leg, given what is known."""
        pop, n_nodes = self.pop, self.city.n_nodes
        start = self._start_estimate(plans)
        cost = np.full((pop.n_legs, 3), np.inf)
        clock = np.zeros((pop.n_legs, 3))
        cost[:, WALK], clock[:, WALK] = choice.walk_cost(self.walk_s), self.walk_s

        n_legs = pop.n_legs
        routes = np.full((n_legs, routing.MAX_ROUTE), -1, dtype=np.int32)
        route_len = np.zeros(n_legs, dtype=np.int32)
        cars = np.flatnonzero(self.can_drive)
        slot = (start[cars] // routing.BIN).astype(np.int64)
        queries, which = np.unique(pop.leg_from[cars] * routing.N_BINS + slot, return_inverse=True)
        origin, slots = queries // routing.N_BINS, queries % routing.N_BINS
        ptr, adj = self.drive_adj
        _, via = routing.drive_trees(ptr, adj, self.city.link_to, plans.link_time, origin,
                                     (slots + 0.5) * routing.BIN)
        found, length = routing.extract_routes(via, self.city.link_from, which,
                                               pop.leg_from[cars], pop.leg_to[cars])
        routes[cars], route_len[cars] = found, length
        cost[cars, CAR], clock[cars, CAR] = self.drive_costs(cars, found, length, start, plans)

        own = self.own
        hour = np.minimum(start[own] // 3600, transit.N_HOURS - 1).astype(np.int64)
        queries, which = np.unique(pop.leg_from[own] * transit.N_HOURS + hour, return_inverse=True)
        tr, ride = self.transit, transit.ride_times(self.transit, self.city, plans.link_time)
        ptr, adj = self.walk_adj
        _, prev = routing.transit_trees(
            ptr, adj, self.city.link_to, self.city.link_length / routing.WALK_SPEED,
            tr.stop_ptr, tr.stop_bp, tr.bp_node, tr.bp_last, plans.wait, ride,
            queries // transit.N_HOURS, queries % transit.N_HOURS,
        )  # fmt: skip
        shape = routing.MAX_RIDES
        board = np.full((n_legs, shape), -1, dtype=np.int32)
        alight = np.full((n_legs, shape), -1, dtype=np.int32)
        walks, rides = np.zeros((n_legs, shape + 1)), np.zeros(n_legs, dtype=np.int32)
        board[own], alight[own], walks[own], rides[own] = routing.extract_itineraries(
            prev, n_nodes, self.walk_between, tr.bp_node, which, pop.leg_from[own], pop.leg_to[own]
        )
        weighted, clock[own, TRANSIT] = routing.itinerary_costs(
            board[own], alight[own], walks[own], rides[own], hour, plans.wait, ride
        )
        cost[own, TRANSIT] = choice.transit_cost(weighted, rides[own], self.vot[own])
        return Options(cost, clock, routes, route_len, board, alight, walks, rides)

    def drive_costs(self, legs, routes, length, start, plans):
        seconds = routing.route_times(routes, length, start[legs], plans.link_time)
        km = self.route_km(routes)
        cost = choice.car_cost(seconds, km, self.parking[legs], self.vot[legs])
        return np.where(length < 0, np.inf, cost), seconds

    def route_km(self, routes: np.ndarray) -> np.ndarray:
        lengths = np.append(self.city.link_length, 0.0)  # index -1 pads routes
        return lengths[routes].sum(axis=1) / 1000.0

    def tour_costs(self, options: Options) -> np.ndarray:
        """(tour, mode) cost of the best way to use each mode, tastes included."""
        n = self.pop.n_tours
        total = np.stack(
            [np.bincount(self.leg_tour, options.leg_cost[self.own, m], minlength=n)
             for m in range(3)], axis=1)
        rides = np.bincount(self.leg_tour, options.rides[self.own], minlength=n)
        allowed = self.allowed.copy()
        allowed[:, TRANSIT] &= rides > 0  # otherwise it is just walking
        return np.where(allowed, total + self.taste, np.inf)

    def current_costs(self, plans: Plans) -> np.ndarray:
        """Cost per tour of sticking to the current plan, under the same knowledge."""
        start, mode = self._start_estimate(plans), self.leg_modes(plans)
        cost = np.where(mode == WALK, choice.walk_cost(self.walk_s), 0.0)
        cars = np.flatnonzero(mode == CAR)
        cost[cars], _ = self.drive_costs(
            cars, plans.routes[cars], plans.route_len[cars], start, plans)
        bus = np.flatnonzero(mode == TRANSIT)
        hour = np.minimum(start[bus] // 3600, transit.N_HOURS - 1).astype(np.int64)
        ride = transit.ride_times(self.transit, self.city, plans.link_time)
        weighted, _ = routing.itinerary_costs(
            plans.board[bus], plans.alight[bus], plans.walks[bus], plans.rides[bus], hour,
            plans.wait, ride)
        cost[bus] = choice.transit_cost(weighted, plans.rides[bus], self.vot[bus])
        total = np.bincount(self.leg_tour, cost[self.own], minlength=self.pop.n_tours)
        return total + self.taste[np.arange(self.pop.n_tours), plans.tour_mode]

    def replan(self, plans: Plans, share: float, rng: np.random.Generator) -> float:
        """A random share of people switch to their best option. Returns the relative gap."""
        options = self.options(plans)
        best = self.tour_costs(options).min(axis=1)
        current = self.current_costs(plans)
        # Tastes can make a cost negative, so the gap is measured against taste-free costs.
        plain = current - self.taste[np.arange(self.pop.n_tours), plans.tour_mode]
        gap = float(np.maximum(current - best, 0.0).sum() / plain.sum())
        self._adopt(plans, options, rng.random(self.pop.n_persons) < share)
        return gap

    def _adopt(self, plans: Plans, options: Options, persons: np.ndarray) -> None:
        tours = persons[self.pop.tour_person]
        plans.tour_mode[tours] = np.argmin(self.tour_costs(options)[tours], axis=1)
        legs = self.own[persons[self.pop.leg_person[self.own]]]
        mode = self.leg_modes(plans)[legs]
        self._adopt_legs(plans, options, legs[mode == CAR], CAR)
        self._adopt_legs(plans, options, legs[mode == TRANSIT], TRANSIT)
        self._plan_departures(plans, options, legs)

    @staticmethod
    def _adopt_legs(plans: Plans, options: Options, legs: np.ndarray, mode: int) -> None:
        names = ("routes", "route_len") if mode == CAR else ("board", "alight", "walks", "rides")
        for name in names:
            getattr(plans, name)[legs] = getattr(options, name)[legs]

    def _plan_departures(self, plans: Plans, options: Options, legs: np.ndarray) -> None:
        legs = legs[self.pop.leg_leader[legs] < 0]
        mode = self.leg_modes(plans)[legs]
        expected = options.leg_clock[legs, mode]
        target = self.pop.leg_target[legs]
        plans.depart[legs] = np.where(
            target >= 0, np.maximum(target - expected - SAFETY_MARGIN, 0.0),
            self.pop.leg_end[legs])


@dataclass
class Learned:
    plans: Plans
    gaps: list[float]
    days: list[DayResult]  # the last few simulated days
    day_plans: list[Plans]  # the plans those days were simulated with


def replan_share(i: int, start: float = 0.5, floor: float = 0.03) -> float:
    return max(start / (1 + i) ** 0.75, floor)


def learn(model: Model, plans: Plans, iterations: int, first_share: float = 0.5, keep: int = 3,
          stream: int = 0, progress: Callable[[int, float], None] | None = None) -> Learned:
    """Run the learning loop and keep the last `keep` days for reporting."""
    gaps, days, day_plans = [], [], []
    for i in range(iterations):
        day = model.simulate(plans)
        if i >= iterations - keep:
            days.append(day)
            day_plans.append(plans.copy())
        model.learn(plans, day)
        rng = np.random.default_rng([model.seed, 404, stream, i])
        gaps.append(model.replan(plans, replan_share(i, first_share), rng))
        if progress:
            progress(i + 1, gaps[-1])
    return Learned(plans, gaps, days, day_plans)

"""One simulated day.

Cars move through a spatial queue model: a vehicle spends at least the free-flow time on a
link, leaves in FIFO order no faster than the link's capacity allows, and can only enter the
next link if there is room, so queues spill back. Passengers queue for vehicles with limited
room. Time advances in one-second steps.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numba import njit

from .routing import BIN, N_BINS

DAY_END = 28 * 3600
STUCK_TIME = 60  # s a blocked vehicle waits before squeezing in, which prevents gridlock
VEHICLE_LENGTH = 7.5
WALK, CAR, TRANSIT, RIDE = range(4)
MODES = ("walk", "car", "transit", "ride")


@dataclass
class DayResult:
    departure: np.ndarray  # per leg, -1 if it never started
    arrival: np.ndarray  # per leg, -1 if it never finished
    waiting: np.ndarray  # per leg, s spent at stops
    in_vehicle: np.ndarray  # per leg, s on board transit
    enter_time: np.ndarray  # (leg, position on route)
    link_time_sum: np.ndarray  # (link, bin of entry)
    link_count: np.ndarray  # (link, bin of entry), completed traversals
    link_flow: np.ndarray  # (link, bin), vehicles leaving
    wait_sum: np.ndarray  # (boarding point, hour)
    wait_count: np.ndarray
    boardings: np.ndarray  # (boarding point,)
    denied: int  # times a passenger was left behind by a full vehicle
    peak_load: np.ndarray  # per line, highest load on any run
    squeezed: int  # vehicles forced through a full link


@njit(cache=True)
def _schedule(cal_head, cal_next, t, leg):
    cal_next[leg] = cal_head[t]
    cal_head[t] = leg


@njit(cache=True)
def _finish(leg, t, arrival, leg_next, planned, min_stay, cal_head, cal_next):
    arrival[leg] = t
    nxt = leg_next[leg]
    if nxt >= 0:
        at = int(max(planned[nxt], t + min_stay[nxt], t + 1))
        if at < DAY_END:
            _schedule(cal_head, cal_next, at, nxt)


@njit(cache=True)
def run_day(
    first_leg, leg_next, mode, planned, min_stay, party, walk_time,
    routes, route_len, board, alight, walks, rides,
    free_time, capacity, storage,
    ev_time, ev_run, ev_bp, run_line, line_capacity, bp_node_count, bp_line,
):  # fmt: skip
    n_legs, n_links = len(mode), len(free_time)
    departure = np.full(n_legs, -1, dtype=np.int64)
    arrival = np.full(n_legs, -1, dtype=np.int64)
    waiting = np.zeros(n_legs, dtype=np.int64)
    in_vehicle = np.zeros(n_legs, dtype=np.int64)
    enter = np.full(routes.shape, -1, dtype=np.int32)
    t_sum = np.zeros((n_links, N_BINS))
    t_cnt = np.zeros((n_links, N_BINS), dtype=np.int64)
    flow = np.zeros((n_links, N_BINS), dtype=np.int64)
    w_sum = np.zeros((bp_node_count, DAY_END // 3600))
    w_cnt = np.zeros((bp_node_count, DAY_END // 3600), dtype=np.int64)
    boardings = np.zeros(bp_node_count, dtype=np.int64)
    peak_load = np.zeros(len(line_capacity), dtype=np.int64)
    denied, squeezed = 0, 0

    cal_head = np.full(DAY_END + 1, -1, dtype=np.int64)
    cal_next = np.full(n_legs, -1, dtype=np.int64)
    stage = np.zeros(n_legs, dtype=np.int64)  # rides completed, for transit legs
    # A leg is in at most one queue: on a link, at a stop, or on board.
    queue_next = np.full(n_legs, -1, dtype=np.int64)
    since = np.zeros(n_legs, dtype=np.int64)
    pos = np.full(n_legs, -1, dtype=np.int64)
    ready = np.zeros(n_legs, dtype=np.int64)

    link_head = np.full(n_links, -1, dtype=np.int64)
    link_tail = np.full(n_links, -1, dtype=np.int64)
    on_link = np.zeros(n_links, dtype=np.int64)
    credit = np.ones(n_links)
    credit_at = np.zeros(n_links, dtype=np.int64)
    blocked = np.full(n_links, -1, dtype=np.int64)
    stop_head = np.full(bp_node_count, -1, dtype=np.int64)
    stop_tail = np.full(bp_node_count, -1, dtype=np.int64)
    cabin = np.full(len(run_line), -1, dtype=np.int64)
    load = np.zeros(len(run_line), dtype=np.int64)

    for leg in first_leg:
        _schedule(cal_head, cal_next, int(min(max(planned[leg], 0), DAY_END - 1)), leg)

    ev, cars = 0, 0
    for t in range(DAY_END):
        # 1. People starting a leg, reaching a stop, or walking up to their destination.
        leg = cal_head[t]
        while leg >= 0:
            following = cal_next[leg]
            m = mode[leg]
            if departure[leg] < 0:
                departure[leg] = t
                since[leg] = t
                if m == WALK:
                    stage[leg] = 1
                    walk = max(int(walk_time[leg]), 1)
                    _schedule(cal_head, cal_next, min(t + walk, DAY_END), leg)
                    leg = following
                    continue
                if m == TRANSIT:
                    walk = max(int(walks[leg, 0]), 1)
                    _schedule(cal_head, cal_next, min(t + walk, DAY_END), leg)
                    leg = following
                    continue
            if m == CAR:
                if route_len[leg] == 0:
                    _finish(leg, t, arrival, leg_next, planned, min_stay, cal_head, cal_next)
                else:
                    link = routes[leg, 0]
                    if on_link[link] < storage[link] or t - since[leg] > 5 * STUCK_TIME:
                        cars += 1
                        pos[leg] = 0
                        enter[leg, 0] = t
                        ready[leg] = t + int(free_time[link])
                        queue_next[leg] = -1
                        if link_tail[link] >= 0:
                            queue_next[link_tail[link]] = leg
                        else:
                            link_head[link] = leg
                        link_tail[link] = leg
                        on_link[link] += 1
                    else:  # no room to pull out yet
                        _schedule(cal_head, cal_next, min(t + 5, DAY_END), leg)
            elif m == TRANSIT and stage[leg] < rides[leg]:
                b = board[leg, stage[leg]]
                since[leg] = t
                queue_next[leg] = -1
                if stop_tail[b] >= 0:
                    queue_next[stop_tail[b]] = leg
                else:
                    stop_head[b] = leg
                stop_tail[b] = leg
            else:
                _finish(leg, t, arrival, leg_next, planned, min_stay, cal_head, cal_next)
            leg = following

        # 2. Transit vehicles at stops: alight, then board in order of arrival.
        while ev < len(ev_time) and ev_time[ev] <= t:
            run, b = ev_run[ev], ev_bp[ev]
            ev += 1
            previous, leg = -1, cabin[run]
            while leg >= 0:
                following = queue_next[leg]
                if alight[leg, stage[leg]] == b:
                    if previous >= 0:
                        queue_next[previous] = following
                    else:
                        cabin[run] = following
                    load[run] -= party[leg]
                    in_vehicle[leg] += t - since[leg]
                    stage[leg] += 1
                    walk = max(int(walks[leg, stage[leg]]), 1)
                    _schedule(cal_head, cal_next, min(t + walk, DAY_END), leg)
                else:
                    previous = leg
                leg = following
            line = run_line[run]
            leg = stop_head[b]
            while leg >= 0 and load[run] + party[leg] <= line_capacity[line]:
                following = queue_next[leg]
                waited = t - since[leg]
                waiting[leg] += waited
                hour = since[leg] // 3600
                w_sum[b, hour] += waited
                w_cnt[b, hour] += 1
                boardings[b] += party[leg]
                load[run] += party[leg]
                since[leg] = t
                queue_next[leg] = cabin[run]
                cabin[run] = leg
                leg = following
            stop_head[b] = leg
            if leg < 0:
                stop_tail[b] = -1
            while leg >= 0:
                denied += party[leg]
                leg = queue_next[leg]
            peak_load[line] = max(peak_load[line], load[run])

        # 3. Cars. The starting link rotates so that no approach has permanent priority.
        if cars == 0:
            continue
        shift = t % n_links
        for k in range(n_links):
            link = k + shift
            if link >= n_links:
                link -= n_links
            if on_link[link] == 0:
                continue
            leg = link_head[link]
            if ready[leg] > t:
                continue
            limit = max(1.0, capacity[link])
            credit[link] = min(limit, credit[link] + capacity[link] * (t - credit_at[link]))
            credit_at[link] = t
            while leg >= 0 and ready[leg] <= t and credit[link] >= 1.0 - 1e-9:
                p = pos[leg]
                final = p == route_len[leg] - 1
                nxt = -1
                if not final:
                    nxt = routes[leg, p + 1]
                    if on_link[nxt] >= storage[nxt]:
                        if blocked[link] < 0:
                            blocked[link] = t
                        if t - blocked[link] <= STUCK_TIME:
                            break
                        squeezed += 1
                blocked[link] = -1
                credit[link] -= 1.0
                following = queue_next[leg]
                link_head[link] = following
                if following < 0:
                    link_tail[link] = -1
                on_link[link] -= 1
                entered = enter[leg, p]
                t_sum[link, entered // BIN] += t - entered
                t_cnt[link, entered // BIN] += 1
                flow[link, t // BIN] += 1
                if final:
                    cars -= 1
                    _finish(leg, t, arrival, leg_next, planned, min_stay, cal_head, cal_next)
                else:
                    pos[leg] = p + 1
                    enter[leg, p + 1] = t
                    ready[leg] = t + int(free_time[nxt])
                    queue_next[leg] = -1
                    if link_tail[nxt] >= 0:
                        queue_next[link_tail[nxt]] = leg
                    else:
                        link_head[nxt] = leg
                    link_tail[nxt] = leg
                    on_link[nxt] += 1
                leg = following
    return (
        departure, arrival, waiting, in_vehicle, enter, t_sum, t_cnt, flow, w_sum, w_cnt,
        boardings, denied, peak_load, squeezed,
    )  # fmt: skip


def link_storage(length: np.ndarray, lanes: np.ndarray, scale: float) -> np.ndarray:
    return np.maximum(length * lanes / VEHICLE_LENGTH * scale, 1.0)

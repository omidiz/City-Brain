"""Transit supply: boarding points, vehicle runs and expected in-vehicle times.

A *boarding point* is one (line, direction, stop). Those of one line direction are
consecutive, so riding is just counting upwards.
"""

from __future__ import annotations

from dataclasses import dataclass

import networkx as nx
import numpy as np

from ..city.network import BUS_DWELL, BUS_MAX_SPEED, METRO_DWELL, METRO_SPEED, City
from .routing import BIN

SERVICE_START, SERVICE_END = 5 * 3600, 26 * 3600
N_HOURS = 28


@dataclass(frozen=True)
class Transit:
    bp_node: np.ndarray
    bp_line: np.ndarray
    bp_last: np.ndarray  # bool: last stop of its direction
    bp_links: tuple[np.ndarray, ...]  # street links to the next stop (empty for metro)
    bp_track_time: np.ndarray  # metro run time to the next stop, dwell included
    directions: tuple[tuple[int, int, int], ...]  # (line index, first bp, last bp)
    headway: np.ndarray  # per line, s
    capacity: np.ndarray  # per line, passengers, unscaled
    stop_ptr: np.ndarray
    stop_bp: np.ndarray

    @property
    def n_bp(self) -> int:
        return len(self.bp_node)


@dataclass(frozen=True)
class Runs:
    """Every stop event of the day, sorted by time."""

    time: np.ndarray
    run: np.ndarray
    bp: np.ndarray
    run_line: np.ndarray


def build_transit(city: City) -> Transit:
    graph = city.drive_graph()
    node, line_of, last, links, track, directions = [], [], [], [], [], []
    for i, line in enumerate(city.lines):
        for stops in (line.stops, line.stops[::-1]):
            first = len(node)
            for s, at in enumerate(stops):
                node.append(at)
                line_of.append(i)
                last.append(s == len(stops) - 1)
                path, run_time = [], 0.0
                if not last[-1]:
                    to = stops[s + 1]
                    if line.mode == "bus":  # buses detour around closed streets
                        nodes = nx.shortest_path(graph, at, to, weight="length")
                        path = [graph[u][v]["id"] for u, v in nx.utils.pairwise(nodes)]
                    else:
                        gap = np.hypot(*(city.node_xy[at] - city.node_xy[to]))
                        run_time = gap / METRO_SPEED + METRO_DWELL
                links.append(np.array(path, dtype=np.int64))
                track.append(run_time)
            directions.append((i, first, len(node) - 1))
    bp_node = np.array(node, dtype=np.int64)
    order = np.argsort(bp_node, kind="stable")
    return Transit(
        bp_node=bp_node,
        bp_line=np.array(line_of, dtype=np.int64),
        bp_last=np.array(last, dtype=bool),
        bp_links=tuple(links),
        bp_track_time=np.array(track),
        directions=tuple(directions),
        headway=np.array([line.headway for line in city.lines]),
        capacity=np.array([line.capacity for line in city.lines], dtype=float),
        stop_ptr=np.searchsorted(bp_node[order], np.arange(city.n_nodes + 1)).astype(np.int64),
        stop_bp=order.astype(np.int64),
    )


def _hop(tr: Transit, city: City, b: int, t: np.ndarray, link_time: np.ndarray) -> np.ndarray:
    """Arrival times at stop b + 1 for vehicles leaving stop b at times t."""
    if len(tr.bp_links[b]) == 0:
        return t + tr.bp_track_time[b]
    centres = (np.arange(link_time.shape[1]) + 0.5) * BIN
    for link in tr.bp_links[b]:
        car = np.interp(t, centres, link_time[link])
        t = t + np.maximum(car, city.link_length[link] / BUS_MAX_SPEED)
    return t + BUS_DWELL


def ride_times(tr: Transit, city: City, link_time: np.ndarray) -> np.ndarray:
    """Expected time from each boarding point to the next, by hour of day."""
    mid = np.arange(N_HOURS) * 3600.0 + 1800.0
    out = np.zeros((tr.n_bp, N_HOURS))
    for b in np.flatnonzero(~tr.bp_last):
        out[b] = _hop(tr, city, b, mid, link_time) - mid
    return out


def schedule_runs(tr: Transit, city: City, link_time: np.ndarray) -> Runs:
    times, runs, bps, run_line = [], [], [], []
    n_runs = 0
    for k, (line, first, last) in enumerate(tr.directions):
        h = tr.headway[line]
        t = np.arange(SERVICE_START + (k % 2) * h / 2, SERVICE_END, h)
        ids = n_runs + np.arange(len(t))
        n_runs += len(t)
        run_line += [line] * len(t)
        for b in range(first, last + 1):
            times.append(t)
            runs.append(ids)
            bps.append(np.full(len(t), b))
            if b < last:
                t = _hop(tr, city, b, t, link_time)
    time = np.round(np.concatenate(times)).astype(np.int64)
    run, bp = np.concatenate(runs), np.concatenate(bps)
    order = np.lexsort((bp, run, time))
    return Runs(time[order], run[order], bp[order], np.array(run_line, dtype=np.int64))

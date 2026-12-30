"""Shortest paths: time-dependent driving, walking, and transit itineraries."""

from __future__ import annotations

import numpy as np
from numba import njit, prange
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from .network import ARTERIAL, BRIDGE, City

WALK_SPEED = 1.25  # m/s along streets
BIN = 300  # s, resolution of learned link travel times
N_BINS = 28 * 3600 // BIN
MAX_ROUTE = 96  # links
MAX_RIDES = 3
WALK_WEIGHT, WAIT_WEIGHT = 2.0, 2.0
BOARD_PENALTY = 240.0  # s-equivalent per boarding


def free_flow_times(city: City) -> np.ndarray:
    """Seconds to traverse each link in free flow, including an average junction delay."""
    junction = np.where((city.link_class == ARTERIAL) | (city.link_class == BRIDGE), 10.0, 6.0)
    return np.ceil(city.link_length / city.link_speed + junction)


def walk_distances(city: City) -> np.ndarray:
    """All-pairs street distance. Closures only affect motor traffic, so they are ignored."""
    n = city.n_nodes
    graph = csr_matrix((city.link_length, (city.link_from, city.link_to)), shape=(n, n))
    return dijkstra(graph)


def out_links(city: City, only_open: bool) -> tuple[np.ndarray, np.ndarray]:
    """CSR adjacency: links leaving each node."""
    ids = np.flatnonzero(city.link_open) if only_open else np.arange(city.n_links)
    ids = ids[np.argsort(city.link_from[ids], kind="stable")]
    ptr = np.searchsorted(city.link_from[ids], np.arange(city.n_nodes + 1))
    return ptr.astype(np.int64), ids.astype(np.int64)


@njit(cache=True)
def _push(keys, vals, size, key, val):
    i = size
    while i > 0:
        parent = (i - 1) >> 1
        if keys[parent] <= key:
            break
        keys[i], vals[i] = keys[parent], vals[parent]
        i = parent
    keys[i], vals[i] = key, val
    return size + 1


@njit(cache=True)
def _pop(keys, vals, size):
    top_key, top_val = keys[0], vals[0]
    size -= 1
    key, val = keys[size], vals[size]
    i = 0
    while True:
        child = 2 * i + 1
        if child >= size:
            break
        if child + 1 < size and keys[child + 1] < keys[child]:
            child += 1
        if keys[child] >= key:
            break
        keys[i], vals[i] = keys[child], vals[child]
        i = child
    keys[i], vals[i] = key, val
    return top_key, top_val, size


@njit(cache=True)
def time_on_link(link_time, link, t):
    """Expected traversal time when entering at t, interpolated between bin centres.

    Interpolation matters: with a step function, everybody leaving in the same bin sees the same
    best route, and whole bins flip between alternatives instead of settling on a mix.
    """
    x = min(max(t / BIN - 0.5, 0.0), link_time.shape[1] - 1.001)
    i = int(x)
    return link_time[link, i] + (x - i) * (link_time[link, i + 1] - link_time[link, i])


@njit(parallel=True, cache=True)
def drive_trees(ptr, adj, link_to, link_time, origin, start):
    """One time-dependent shortest path tree per query.

    Returns arrival times (Q, N) and the last link used to reach each node (Q, N).
    """
    n, q = len(ptr) - 1, len(origin)
    arrival = np.full((q, n), np.inf)
    via = np.full((q, n), -1, dtype=np.int32)
    for k in prange(q):
        keys, vals = np.empty(len(adj) + 2), np.empty(len(adj) + 2, dtype=np.int64)
        arrival[k, origin[k]] = start[k]
        size = _push(keys, vals, 0, start[k], origin[k])
        while size > 0:
            t, u, size = _pop(keys, vals, size)
            if t > arrival[k, u]:
                continue
            for j in range(ptr[u], ptr[u + 1]):
                link = adj[j]
                v = link_to[link]
                tv = t + time_on_link(link_time, link, t)
                if tv < arrival[k, v]:
                    arrival[k, v] = tv
                    via[k, v] = link
                    size = _push(keys, vals, size, tv, v)
    return arrival, via


@njit(parallel=True, cache=True)
def extract_routes(via, link_from, query, origin, dest):
    """Read link sequences out of the trees. Length -1 marks an unreachable destination."""
    m = len(query)
    routes = np.full((m, MAX_ROUTE), -1, dtype=np.int32)
    length = np.zeros(m, dtype=np.int32)
    for i in prange(m):
        node, n = dest[i], 0
        while node != origin[i]:
            link = via[query[i], node]
            if link < 0 or n == MAX_ROUTE:
                n = -1
                break
            routes[i, n] = link
            n += 1
            node = link_from[link]
        length[i] = n
        for j in range(n // 2):
            routes[i, j], routes[i, n - 1 - j] = routes[i, n - 1 - j], routes[i, j]
    return routes, length


@njit(parallel=True, cache=True)
def route_times(routes, length, start, link_time):
    """Time to drive given routes under given link times."""
    out = np.zeros(len(length))
    for i in prange(len(length)):
        t = start[i]
        for j in range(length[i]):
            t += time_on_link(link_time, routes[i, j], t)
        out[i] = t - start[i]
    return out


@njit(parallel=True, cache=True)
def transit_trees(
    ptr, adj, link_to, walk_time, stop_ptr, stop_bp, bp_node, bp_last, wait, ride, origin, hour
):
    """Least generalised cost tree over streets (walking) and boarding points (riding).

    Nodes 0..N-1 are street nodes; N + b is "on board, at boarding point b".
    """
    n, nb, q = len(ptr) - 1, len(bp_node), len(origin)
    cost = np.full((q, n + nb), np.inf)
    prev = np.full((q, n + nb), -1, dtype=np.int32)
    for k in prange(q):
        cap = len(adj) + 3 * nb + 2
        keys, vals = np.empty(cap), np.empty(cap, dtype=np.int64)
        h = hour[k]
        cost[k, origin[k]] = 0.0
        size = _push(keys, vals, 0, 0.0, origin[k])
        while size > 0:
            c, u, size = _pop(keys, vals, size)
            if c > cost[k, u]:
                continue
            if u < n:
                for j in range(ptr[u], ptr[u + 1]):
                    v = link_to[adj[j]]
                    cv = c + WALK_WEIGHT * walk_time[adj[j]]
                    if cv < cost[k, v]:
                        cost[k, v], prev[k, v] = cv, u
                        size = _push(keys, vals, size, cv, v)
                for j in range(stop_ptr[u], stop_ptr[u + 1]):
                    b = stop_bp[j]
                    if bp_last[b]:
                        continue
                    cv = c + WAIT_WEIGHT * wait[b, h] + BOARD_PENALTY
                    if cv < cost[k, n + b]:
                        cost[k, n + b], prev[k, n + b] = cv, u
                        size = _push(keys, vals, size, cv, n + b)
            else:
                b = u - n
                v = bp_node[b]
                if c < cost[k, v]:
                    cost[k, v], prev[k, v] = c, u
                    size = _push(keys, vals, size, c, v)
                if not bp_last[b]:
                    cv = c + ride[b, h]
                    if cv < cost[k, u + 1]:
                        cost[k, u + 1], prev[k, u + 1] = cv, u
                        size = _push(keys, vals, size, cv, u + 1)
    return cost, prev


@njit(parallel=True, cache=True)
def extract_itineraries(prev, n_nodes, walk_between, bp_node, query, origin, dest):
    """Turn transit trees into (board, alight) pairs and the walks around them.

    `walks[i, r]` precedes ride r; `walks[i, n_rides]` is the final walk. n_rides is -1 when
    more than MAX_RIDES would be needed.
    """
    m = len(query)
    board = np.full((m, MAX_RIDES), -1, dtype=np.int32)
    alight = np.full((m, MAX_RIDES), -1, dtype=np.int32)
    walks = np.zeros((m, MAX_RIDES + 1))
    rides = np.zeros(m, dtype=np.int32)
    for i in prange(m):
        k, node, n = query[i], dest[i], 0
        while node != origin[i]:
            p = prev[k, node]
            if p < 0:
                n = -1
                break
            if node < n_nodes and p >= n_nodes:  # stepped off a vehicle
                if n == MAX_RIDES:
                    n = -1
                    break
                alight[i, n] = p - n_nodes
            elif node >= n_nodes and p < n_nodes:  # got on
                board[i, n] = node - n_nodes
                n += 1
            node = p
        rides[i] = n
        if n < 0:
            continue
        for j in range(n // 2):
            board[i, j], board[i, n - 1 - j] = board[i, n - 1 - j], board[i, j]
            alight[i, j], alight[i, n - 1 - j] = alight[i, n - 1 - j], alight[i, j]
        at = origin[i]
        for j in range(n):
            walks[i, j] = walk_between[at, bp_node[board[i, j]]]
            at = bp_node[alight[i, j]]
        walks[i, n] = walk_between[at, dest[i]]
    return board, alight, walks, rides


@njit(parallel=True, cache=True)
def itinerary_costs(board, alight, walks, rides, hour, wait, ride):
    """(generalised cost, clock time) of itineraries; infinite cost if not usable."""
    m = len(rides)
    cost, clock = np.full(m, np.inf), np.zeros(m)
    for i in prange(m):
        if rides[i] < 0:
            continue
        h, walk, waiting, riding = hour[i], walks[i, rides[i]], 0.0, 0.0
        for r in range(rides[i]):
            walk += walks[i, r]
            waiting += wait[board[i, r], h]
            for b in range(board[i, r], alight[i, r]):
                riding += ride[b, h]
        cost[i] = (
            WALK_WEIGHT * walk + WAIT_WEIGHT * waiting + riding + BOARD_PENALTY * rides[i]
        )
        clock[i] = walk + waiting + riding
    return cost, clock

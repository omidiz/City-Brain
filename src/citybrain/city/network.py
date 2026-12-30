"""City description: streets, land use and transit lines.

`City` is the shared data format. `synthetic_city` fills it with an invented city; an
OpenStreetMap importer can fill the same structure without touching the engine.
Units are metres, seconds and vehicles unless a name says otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

import networkx as nx
import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

from ..scenario import Scenario

LOCAL, ARTERIAL, BRIDGE = 0, 1, 2
#                  km/h, lanes, veh/h/lane
ROAD_CLASSES = {LOCAL: (30.0, 1, 450.0), ARTERIAL: (50.0, 2, 650.0), BRIDGE: (50.0, 2, 650.0)}

METRO_SPEED = 15.0  # m/s between stations, excluding dwell
METRO_DWELL = 40.0  # s, includes acceleration losses
BUS_DWELL = 20.0
BUS_MAX_SPEED = 8.5  # m/s in free flow
MAX_STATION_DETOUR = 2500.0


class ScenarioError(ValueError):
    """The scenario cannot be applied to this city."""


@dataclass(frozen=True)
class Line:
    id: str
    mode: str  # "metro" | "bus"
    stops: tuple[int, ...]  # node ids, in order
    headway: float  # s
    capacity: int  # passengers per vehicle, unscaled
    color: str = "#888888"


@dataclass(frozen=True)
class City:
    node_xy: np.ndarray  # (N, 2) metres
    node_district: np.ndarray  # (N,)
    district_names: tuple[tuple[str, str], ...]  # (en, fa)
    link_from: np.ndarray
    link_to: np.ndarray
    link_length: np.ndarray
    link_speed: np.ndarray  # m/s
    link_capacity: np.ndarray  # veh/s, unscaled
    link_lanes: np.ndarray
    link_class: np.ndarray
    link_road: np.ndarray  # undirected road id; both directions share it
    link_open: np.ndarray  # bool, for motor traffic
    residential: np.ndarray  # (N,) weights
    jobs: np.ndarray  # (N,) weights
    parking_cost: np.ndarray  # (N,) money units per car tour that parks here
    income_bias: np.ndarray  # (N,) positive = richer area
    schools: np.ndarray
    shops: np.ndarray
    service_centers: np.ndarray
    lines: tuple[Line, ...]
    river: np.ndarray  # polyline, for display

    @property
    def n_nodes(self) -> int:
        return len(self.node_xy)

    @property
    def n_links(self) -> int:
        return len(self.link_from)

    @property
    def n_roads(self) -> int:
        return int(self.link_road.max()) + 1

    def drive_graph(self) -> nx.DiGraph:
        g = nx.DiGraph()
        g.add_nodes_from(range(self.n_nodes))
        for i in np.flatnonzero(self.link_open):
            a, b = int(self.link_from[i]), int(self.link_to[i])
            g.add_edge(a, b, length=self.link_length[i], id=i)
        return g

    def metro(self) -> Line:
        return next(line for line in self.lines if line.mode == "metro")

    def apply(self, scenario: Scenario) -> City:
        """Return a new city with the scenario's supply-side changes applied."""
        city = self
        for name, ids in (
            ("station", scenario.new_stations),
            ("service centre", scenario.service_centers),
        ):
            if any(not 0 <= n < self.n_nodes for n in ids):
                raise ScenarioError(f"Unknown node for {name}")
        if scenario.closed_roads:
            if any(not 0 <= r < self.n_roads for r in scenario.closed_roads):
                raise ScenarioError("Unknown road id")
            is_open = self.link_open & ~np.isin(self.link_road, scenario.closed_roads)
            city = replace(city, link_open=is_open)
            if not nx.is_strongly_connected(city.drive_graph()):
                raise ScenarioError("These closures would cut part of the city off")
        if scenario.new_stations:
            line = city.metro()
            for node in scenario.new_stations:
                line = replace(line, stops=insert_station(self.node_xy, line.stops, node))
            city = replace(city, lines=tuple(line if x.mode == "metro" else x for x in city.lines))
        if scenario.service_centers:
            merged = np.unique(np.concatenate([self.service_centers, scenario.service_centers]))
            city = replace(city, service_centers=merged.astype(np.int64))
        if scenario.headways_min:
            known = {line.id for line in city.lines}
            if unknown := set(scenario.headways_min) - known:
                raise ScenarioError(f"Unknown transit line: {', '.join(sorted(unknown))}")
            if any(not 1.5 <= h <= 60 for h in scenario.headways_min.values()):
                raise ScenarioError("Headways must be between 1.5 and 60 minutes")
            city = replace(
                city,
                lines=tuple(
                    replace(x, headway=60.0 * scenario.headways_min[x.id])
                    if x.id in scenario.headways_min
                    else x
                    for x in city.lines
                ),
            )
        return city


def walk_distances(city: City) -> np.ndarray:
    """All-pairs street distance. Closures only affect motor traffic, so they are ignored."""
    n = city.n_nodes
    graph = csr_matrix((city.link_length, (city.link_from, city.link_to)), shape=(n, n))
    return dijkstra(graph)


def insert_station(xy: np.ndarray, stops: tuple[int, ...], node: int) -> tuple[int, ...]:
    """Insert a station where it adds the least track: between two stations or at an end."""
    if node in stops:
        raise ScenarioError("There is already a metro station here")

    def dist(a: int, b: int) -> float:
        return float(np.hypot(*(xy[a] - xy[b])))

    options = [(dist(node, stops[0]), 0), (dist(stops[-1], node), len(stops))]
    for i in range(1, len(stops)):
        a, b = stops[i - 1], stops[i]
        options.append((dist(a, node) + dist(node, b) - dist(a, b), i))
    extra, at = min(options)
    if extra > MAX_STATION_DETOUR:
        raise ScenarioError("Too far from the existing metro line")
    return stops[:at] + (int(node),) + stops[at:]


DISTRICTS = (
    ("Northgate", "دروازه شمال"),
    ("Old Centre", "مرکز شهر"),
    ("Southmoor", "دشت جنوب"),
    ("Westfield", "کشتزار غرب"),
    ("Eastbank North", "کرانه شمال‌شرق"),
    ("Eastbank", "کرانه شرق"),
    ("Millbrook", "آسیاب‌رود"),
)


def synthetic_city(seed: int = 0, n: int = 16, spacing: float = 400.0) -> City:
    """A 6 x 6 km city split by a river with three bridges.

    Jobs concentrate west of the river while about a third of residents live east of it, so
    the bridges are a natural bottleneck.
    """
    rng = np.random.default_rng([seed, 101])
    river_col = 9  # the river runs between columns 9 and 10
    bridge_rows = {3, 8, 12}
    art_rows, art_cols = {3, 8, 12}, {2, 6, 9, 10, 12}

    def nid(col: int, row: int) -> int:
        return row * n + col

    col, row = np.meshgrid(np.arange(n), np.arange(n))
    col, row = col.ravel(), row.ravel()
    xy = np.stack([col * spacing, row * spacing], axis=1).astype(float)
    xy += rng.uniform(-45, 45, xy.shape)
    xy[:, 0] += np.where(col > river_col, 160.0, 0.0)  # room for the river

    roads: list[tuple[int, int, int]] = []
    optional: list[int] = []
    for r in range(n):
        for c in range(n):
            if c + 1 < n:
                if c == river_col:
                    if r in bridge_rows:
                        roads.append((nid(c, r), nid(c + 1, r), BRIDGE))
                else:
                    cls = ARTERIAL if r in art_rows else LOCAL
                    if cls == LOCAL:
                        optional.append(len(roads))
                    roads.append((nid(c, r), nid(c + 1, r), cls))
            if r + 1 < n:
                cls = ARTERIAL if c in art_cols else LOCAL
                if cls == LOCAL:
                    optional.append(len(roads))
                roads.append((nid(c, r), nid(c, r + 1), cls))

    # Drop some local streets so the grid is not perfectly regular, keeping the city connected
    # after the loss of any single street.
    graph = nx.Graph([(a, b) for a, b, _ in roads])
    dropped: set[int] = set()
    for i in rng.permutation(optional):
        if len(dropped) >= 0.12 * len(optional):
            break
        a, b, _ = roads[i]
        graph.remove_edge(a, b)
        if nx.is_connected(graph) and not nx.has_bridges(graph):
            dropped.add(int(i))
        else:
            graph.add_edge(a, b)
    roads = [road for i, road in enumerate(roads) if i not in dropped]

    a, b, cls = (np.array(x, dtype=np.int64) for x in zip(*roads, strict=True))
    link_from, link_to = np.concatenate([a, b]), np.concatenate([b, a])
    link_class = np.concatenate([cls, cls])
    speed, lanes, cap = (
        np.array([ROAD_CLASSES[c][k] for c in link_class], dtype=float) for k in range(3)
    )

    def bump(cx: float, cy: float, width: float) -> np.ndarray:
        return np.exp(-((col - cx) ** 2 + (row - cy) ** 2) / (2 * width**2))

    park = (np.abs(col - 3) <= 1) & (np.abs(row - 14) <= 1)
    residential = (
        0.35
        + 0.9 * bump(13, 5, 2.6)
        + 0.8 * bump(13, 12, 2.4)
        + 0.6 * bump(2, 4, 2.5)
        + 0.5 * bump(6, 13, 2.5)
        + 0.3 * bump(6, 8, 2.0)
    )
    jobs = (
        0.04 + 3.0 * bump(6, 8, 1.4) + 0.5 * bump(2, 11, 1.3) + 0.35 * bump(12, 8, 1.0)
        + 0.3 * bump(7, 2, 1.2)
    )
    residential[park] = 0.0
    jobs[park] = 0.0
    east = col > river_col
    district = np.select(
        [
            east & (row >= 11), east & (row >= 7), east,
            (np.abs(col - 6) <= 2) & (np.abs(row - 8) <= 2),
            row >= 11, row <= 4,
        ],
        [4, 5, 6, 1, 0, 2],
        default=3,
    )

    def path(*corners: tuple[int, int]) -> tuple[int, ...]:
        """Every node along straight grid segments between the corners."""
        out = [nid(*corners[0])]
        for (c0, r0), (c1, r1) in zip(corners, corners[1:], strict=False):
            steps = max(abs(c1 - c0), abs(r1 - r0))
            dc, dr = np.sign(c1 - c0), np.sign(r1 - r0)
            out += [nid(c0 + dc * k, r0 + dr * k) for k in range(1, steps + 1)]
        return tuple(int(x) for x in out)

    metro = tuple(nid(*p) for p in [(0, 11), (2, 10), (4, 9), (6, 8), (8, 8), (10, 8), (12, 8)])
    lines = (
        Line("M1", "metro", metro, 300.0, 600, "#d6336c"),
        Line("B1", "bus", path((15, 3), (6, 3), (6, 8)), 480.0, 90, "#1c7ed6"),
        Line("B2", "bus", path((15, 12), (6, 12), (6, 8)), 480.0, 90, "#2b8a3e"),
        Line("B3", "bus", path((12, 1), (12, 15)), 480.0, 90, "#e67700"),
        Line("B4", "bus", path((2, 1), (2, 13)), 480.0, 90, "#7048e8"),
        Line("B5", "bus", path((6, 15), (6, 0)), 480.0, 90, "#0c8599"),
    )
    river_y = np.linspace(-600, (n - 1) * spacing + 600, 40)
    river_x = river_col * spacing + 280 + 40 * np.sin(river_y / 900)

    return City(
        node_xy=xy,
        node_district=district,
        district_names=DISTRICTS,
        link_from=link_from,
        link_to=link_to,
        link_length=np.hypot(*(xy[link_from] - xy[link_to]).T),
        link_speed=speed / 3.6,
        link_capacity=lanes * cap / 3600.0,
        link_lanes=lanes,
        link_class=link_class,
        link_road=np.concatenate([np.arange(len(a)), np.arange(len(a))]),
        link_open=np.ones(len(link_from), dtype=bool),
        residential=residential,
        jobs=jobs,
        parking_cost=6.0 * bump(6, 8, 1.8),
        income_bias=1.0 * bump(6, 13, 3) + 0.6 * bump(13, 12, 3) - 1.0 * bump(13, 4, 3.5)
        - 0.5 * bump(2, 4, 3),
        schools=np.array([nid(*p) for p in [(3, 5), (5, 12), (8, 5), (11, 13), (13, 9), (13, 4)]]),
        shops=np.array(
            [nid(*p) for p in [(6, 8), (7, 9), (2, 8), (6, 3), (6, 12), (12, 3), (12, 8), (13, 12)]]
        ),
        service_centers=np.array([nid(4, 6)]),
        lines=lines,
        river=np.stack([river_x, river_y], axis=1),
    )

import { MapLibreOverlay } from "@deck.gl/maplibre";
import { PathLayer, PolygonLayer, ScatterplotLayer } from "@deck.gl/layers";
import { TripsLayer } from "@deck.gl/geo-layers";
import { Map as BaseMap, Marker, NavigationControl, setWorkerUrl } from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url";
import "maplibre-gl/dist/maplibre-gl.css";
import type { City, Line, Run } from "./data";
import { BUS, CAR, METRO, type Rgb, divergingColor, speedColor } from "./colors";
import { num, pick, t } from "./i18n";

setWorkerUrl(workerUrl);

export type View = "before" | "after" | "difference" | "people";
export type Tool = "road" | "station" | "centre" | null;
type Point = [number, number];
type TripDatum = { path: Point[]; times: number[]; color: Rgb; wide: boolean };

export const FLOW_STEPS: [number, number, number] = [50, 150, 350];
export const PEOPLE_STEPS: [number, number, number] = [1, 3, 8];
const METRES = 1 / 111_320;
const SIDE = 44; // m between the middle of a street and each direction's line
const TRAIL = 150; // s of simulated time

export interface MapState {
  city: City;
  base: Run;
  run: Run;
  view: View;
  time: number;
  draft: { closed: Set<number>; stations: Set<number>; centres: Set<number> } | null;
}

export class CityMap {
  private map: BaseMap;
  private overlay: MapLibreOverlay;
  private labels: { marker: Marker; el: HTMLElement; district: number }[] = [];
  private links: { id: number; road: number; path: Point[] }[] = [];
  private trips = new WeakMap<Run, TripDatum[]>();
  private state: MapState | null = null;
  tool: Tool = null;
  onRoad: (road: number) => void = () => {};
  onNode: (node: number) => void = () => {};

  constructor(container: HTMLElement, private tip: HTMLElement) {
    this.map = new BaseMap({
      container,
      style: {
        version: 8, sources: {},
        layers: [{ id: "land", type: "background", paint: { "background-color": "#e8ece6" } }],
      },
      center: [0.0275, 0.0265], zoom: 12.6, minZoom: 11, maxZoom: 17,
      attributionControl: false, dragRotate: false, pitchWithRotate: false,
    });
    this.map.touchZoomRotate.disableRotation();
    this.map.addControl(new NavigationControl({ showCompass: false }), "top-right");
    this.overlay = new MapLibreOverlay({
      layers: [], pickingRadius: 6,
      getCursor: ({ isHovering }) => (this.tool ? "crosshair" : isHovering ? "pointer" : "grab"),
      onClick: (info) => this.click(info),
      onHover: (info) => this.hover(info),
    });
    this.map.addControl(this.overlay);
  }

  setCity(city: City): void {
    const back = city.roads.length;
    city.roads.forEach(({ a, b }, road) => {
      this.links.push({ id: road, road, path: shifted(city.nodes[a], city.nodes[b]) });
      this.links.push({ id: road + back, road, path: shifted(city.nodes[b], city.nodes[a]) });
    });
    city.districts.forEach((_, district) => {
      const inside = city.nodes.filter((_, i) => city.node_district[i] === district);
      const middle = [0, 1].map((k) => inside.reduce((s, p) => s + p[k], 0) / inside.length) as Point;
      const el = document.createElement("div");
      el.className = "district";
      const marker = new Marker({ element: el, offset: [0, -21] }).setLngLat(middle).addTo(this.map);
      this.labels.push({ marker, el, district });
    });
    this.fit(city);
  }

  fit(city: City): void {
    const xs = city.nodes.map((p) => p[0]), ys = city.nodes.map((p) => p[1]);
    this.map.resize();
    // On wide screens the legend floats at the start edge (see style.css); stay clear of it.
    const room = matchMedia("(max-width: 1300px)").matches ? 24 : 310;
    const rtl = document.documentElement.dir === "rtl";
    this.map.fitBounds(
      [[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]],
      {
        padding: { top: 76, bottom: 40, left: rtl ? 48 : room, right: rtl ? room : 48 },
        animate: false,
      },
    );
  }

  private tripsOf(run: Run, city: City): TripDatum[] {
    let trips = this.trips.get(run);
    if (!trips) {
      const at = (nodes: number[]) => nodes.map((n) => city.nodes[n]);
      trips = run.trips.cars.map(([nodes, times]) =>
        ({ path: at(nodes), times, color: CAR, wide: false }));
      for (const [line, nodes, times] of run.trips.transit) {
        const metro = run.lines[line].mode === "metro";
        trips.push({ path: at(nodes), times, color: metro ? METRO : BUS, wide: metro });
      }
      this.trips.set(run, trips);
    }
    return trips;
  }

  render(state: MapState): void {
    this.state = state;
    const { city, base, run, view, time, draft } = state;
    const shown = view === "before" ? base : run;
    const slot = this.slot(state);
    const closed = draft?.closed ?? new Set(view === "before" ? [] : run.scenario.closed_roads);
    const centres = draft
      ? [...new Set([...city.service_centers, ...draft.centres])] : shown.service_centers;
    const added = new Set(draft?.stations ?? (view === "before" ? [] : run.scenario.new_stations));
    const newCentre = new Set(centres.filter((n) => !city.service_centers.includes(n)));
    const metro = shown.lines.filter((l) => l.mode === "metro");
    const faded = view === "people";
    const key = `${view}/${slot}/${closed.size}/${[...closed].join()}`;

    const width = (id: number) => {
      const cars = view === "difference"
        ? Math.abs(run.flow[id][slot] - base.flow[id][slot]) : shown.flow[id][slot];
      return 12 + Math.min(cars, 1400) / 14;
    };
    const color = (id: number): Rgb =>
      faded ? [200, 207, 208]
        : view === "difference"
          ? divergingColor(run.flow[id][slot] - base.flow[id][slot], FLOW_STEPS)
          : speedColor(shown.speed[id][slot]);

    this.overlay.setProps({
      layers: [
        new PolygonLayer({
          id: "river", data: [riverPolygon(city.river)], getPolygon: (d: Point[]) => d,
          getFillColor: [176, 205, 220], stroked: false,
        }),
        new PathLayer({
          id: "roads", data: this.links, pickable: true, widthUnits: "meters", widthMinPixels: 1,
          getPath: (d) => d.path,
          getWidth: (d) => (faded ? 14 : width(d.id)),
          getColor: (d) => (closed.has(d.road) ? [255, 255, 255, 0] : color(d.id)),
          updateTriggers: { getWidth: [key, run, base], getColor: [key, run, base] },
        }),
        new PathLayer({
          id: "closed", widthUnits: "pixels", getWidth: 5, getColor: [181, 48, 47],
          data: this.links.filter((d) => closed.has(d.road) && d.id === d.road)
            .flatMap((d) => dashes(d.path)),
          getPath: (d: Point[]) => d,
        }),
        faded && new ScatterplotLayer({
          id: "homes", pickable: true,
          data: city.nodes.map((p, i) => ({ p, i })).filter(({ i }) => city.residential[i] > 0.05),
          getPosition: (d) => d.p,
          getRadius: (d) => 55 + 120 * city.residential[d.i],
          getFillColor: (d) => [...divergingColor(run.home_clear[d.i] ? run.home_change[d.i] : 0, PEOPLE_STEPS), 235] as [number, number, number, number],
          stroked: true, getLineColor: [255, 255, 255], lineWidthMinPixels: 1,
          updateTriggers: { getFillColor: [run] },
        }),
        new PathLayer<Line>({
          id: "metro", data: metro, widthUnits: "pixels", getWidth: 3.5, capRounded: true,
          jointRounded: true, getPath: (l) => l.stops.map((n) => city.nodes[n]),
          getColor: [...METRO, faded ? 110 : 255] as [number, number, number, number],
          updateTriggers: { getPath: [run, view], getColor: [faded] },
        }),
        view !== "difference" && !faded && new TripsLayer<TripDatum>({
          id: `trips-${view}`, data: this.tripsOf(shown, city),
          getPath: (d) => d.path, getTimestamps: (d) => d.times, getColor: (d) => d.color,
          getWidth: (d) => (d.wide ? 7 : 3.5), widthUnits: "pixels", capRounded: true,
          currentTime: time, trailLength: TRAIL, fadeTrail: true,
        }),
        new ScatterplotLayer({
          id: "schools", data: city.schools.map((n) => ({ n, kind: "school" })), pickable: true,
          getPosition: (d) => city.nodes[d.n], radiusUnits: "pixels", getRadius: 4,
          getFillColor: [242, 166, 0], stroked: true, getLineColor: [60, 45, 0],
          lineWidthUnits: "pixels", getLineWidth: 1, visible: !faded,
        }),
        new ScatterplotLayer({
          id: "stations", pickable: true,
          data: [...new Set([...metro.flatMap((l) => l.stops), ...added])]
            .map((n) => ({ n, kind: "station" })),
          getPosition: (d) => city.nodes[d.n], radiusUnits: "pixels",
          getRadius: (d) => (added.has(d.n) ? 8 : 5), getFillColor: [255, 255, 255],
          stroked: true, getLineColor: METRO, lineWidthUnits: "pixels",
          getLineWidth: (d) => (added.has(d.n) ? 4 : 2.5),
          updateTriggers: { getRadius: [[...added].join()], getLineWidth: [[...added].join()] },
        }),
        new ScatterplotLayer({
          id: "centres", data: centres.map((n) => ({ n, kind: "centre" })), pickable: true,
          getPosition: (d) => city.nodes[d.n], radiusUnits: "pixels",
          getRadius: (d) => (newCentre.has(d.n) ? 9 : 6), getFillColor: [23, 74, 124],
          stroked: true, getLineColor: [255, 255, 255], lineWidthUnits: "pixels", getLineWidth: 2.5,
          updateTriggers: { getRadius: [[...newCentre].join()] },
        }),
      ],
    });
    for (const { el, district } of this.labels) el.textContent = pick(city.districts[district]);
  }

  private slot({ city, time }: MapState): number {
    const slots = this.state!.base.delay.length;
    const at = Math.floor((time - city.first_hour * 3600) / city.slot_seconds);
    return Math.min(Math.max(at, 0), slots - 1);
  }

  private click(info: { object?: unknown; coordinate?: number[] | null; layer?: { id: string } | null }): void {
    if (!this.state || !this.tool || !info.coordinate) return;
    if (this.tool === "road") {
      const link = info.object as { road?: number } | undefined;
      if (link?.road !== undefined) this.onRoad(link.road);
      return;
    }
    const [x, y] = info.coordinate;
    let best = 0, nearest = Infinity;
    this.state.city.nodes.forEach(([a, b], i) => {
      const d = Math.hypot(a - x, b - y);
      if (d < nearest) [best, nearest] = [i, d];
    });
    if (nearest < 260 * METRES) this.onNode(best);
  }

  private hover(info: { object?: any; x: number; y: number; layer?: { id: string } | null }): void {
    const text = info.object && this.state ? this.describe(info.layer?.id ?? "", info.object) : "";
    this.tip.hidden = !text;
    if (!text) return;
    this.tip.textContent = text;
    const room = this.tip.parentElement!.clientWidth;
    this.tip.style.left = `${Math.min(info.x + 14, room - this.tip.offsetWidth - 8)}px`;
    this.tip.style.top = `${info.y + 14}px`;
  }

  private describe(layer: string, object: any): string {
    const { city, base, run, view } = this.state!;
    const slot = this.slot(this.state!);
    if (layer === "schools") return t("school");
    if (layer === "stations") return t("station");
    if (layer === "centres") return t("serviceCentre");
    if (layer === "homes") {
      const name = pick(city.districts[city.node_district[object.i]]);
      return run.home_clear[object.i]
        ? `${name}: ${num(run.home_change[object.i], 1, true)} (${t("burdenUnit")})`
        : `${name}: ${t("unclear")}`;
    }
    if (layer !== "roads" || view === "people") return "";
    const closed = this.state!.draft?.closed.has(object.road)
      ?? (view !== "before" && run.scenario.closed_roads.includes(object.road));
    if (closed) return t("closedRoad");
    if (view === "difference") {
      return `${num(run.flow[object.id][slot] - base.flow[object.id][slot], 0, true)} ${t("perHour")}`;
    }
    const shown = view === "before" ? base : run;
    return `${num(shown.flow[object.id][slot])} ${t("perHour")}, ${num(shown.speed[object.id][slot])}% ${t("ofFree")}`;
  }
}

/** Each direction is drawn on its own (right-hand) side of the street. */
function shifted(a: Point, b: Point): Point[] {
  const dx = b[0] - a[0], dy = b[1] - a[1], length = Math.hypot(dx, dy);
  const ox = (dy / length) * SIDE * METRES, oy = (-dx / length) * SIDE * METRES;
  return [[a[0] + ox, a[1] + oy], [b[0] + ox, b[1] + oy]];
}

function dashes([a, b]: Point[]): Point[][] {
  const at = (f: number): Point => [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
  return [0, 1, 2, 3, 4].map((i) => [at(i / 5 + 0.03), at(i / 5 + 0.14)]);
}

function riverPolygon(line: Point[]): Point[] {
  const half = 115 * METRES;
  return [
    ...line.map(([x, y]) => [x - half, y] as Point),
    ...[...line].reverse().map(([x, y]) => [x + half, y] as Point),
  ];
}

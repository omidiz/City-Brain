export type Lang = "en" | "fa";
export type Text = Record<Lang, string>;
export type Interval = { mean: number; low: number; high: number };

export interface Scenario {
  closed_roads: number[];
  new_stations: number[];
  school_shift_min: number;
  service_centers: number[];
  headways_min: Record<string, number>;
}

export interface Line {
  id: string;
  mode: "metro" | "bus";
  stops: number[];
  headway_min: number;
  color: string;
}

export interface City {
  nodes: [number, number][];
  node_district: number[];
  districts: Text[];
  roads: { a: number; b: number; class: number }[];
  residential: number[];
  jobs: number[];
  schools: number[];
  shops: number[];
  service_centers: number[];
  river: [number, number][];
  lines: Line[];
  slot_seconds: number;
  first_hour: number;
  last_hour: number;
  people: number;
  agents: number;
}

export interface Change<T> {
  scalars: Record<string, T>;
  homes_better: T;
  homes_worse: T;
  by_income: T[];
  by_district: T[];
}

export type Trip = [number[], number[]];
export type VehicleRun = [number, number[], number[]];

export interface Run {
  scenario: Scenario;
  metrics: Record<string, number>;
  change: Change<number>;
  flow: number[][];
  speed: number[][];
  delay: number[];
  home_change: number[];
  home_clear: boolean[];
  lines: Line[];
  service_centers: number[];
  trips: { cars: Trip[]; transit: VehicleRun[] };
}

export type Question = "metro" | "school" | "service" | "waiting" | "closure";

export interface Case {
  id: string;
  question: Question;
  title: Text;
  scenario: Scenario;
  change: Change<Interval>;
}

export interface Study {
  seeds: number;
  baseline: Record<string, Interval>;
  cases: Case[];
}

export const emptyScenario = (): Scenario => ({
  closed_roads: [], new_stations: [], school_shift_min: 0, service_centers: [], headways_min: {},
});

async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  return response.json() as Promise<T>;
}

export const loadCity = () => getJson<City>("data/city.json");
export const loadStudy = () => getJson<Study>("data/study.json");

const cache = new Map<string, Promise<Run>>();
export function loadRun(id: string): Promise<Run> {
  let run = cache.get(id);
  if (!run) {
    run = getJson<Run>(`data/runs/${id}.json`);
    run.catch(() => cache.delete(id));
    cache.set(id, run);
  }
  return run;
}

/** The static demo has no server behind it; custom scenarios need one. */
export async function hasServer(): Promise<boolean> {
  try {
    return (await getJson<{ ok: boolean }>("api/health")).ok === true;
  } catch {
    return false;
  }
}

export async function simulate(
  scenario: Scenario, onProgress: (share: number) => void,
): Promise<Run> {
  const response = await fetch("api/runs", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(scenario),
  });
  const body = await response.json();
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : "Invalid scenario");
  }
  for (;;) {
    const job = await getJson<{
      status: string; progress: number; result: Run | null; error: string | null;
    }>(`api/runs/${body.id}`);
    if (job.status === "done" && job.result) return job.result;
    if (job.status === "failed") throw new Error(job.error ?? "The simulation failed");
    onProgress(job.progress);
    await new Promise((resolve) => setTimeout(resolve, 400));
  }
}

import "@fontsource-variable/overpass";
import "@fontsource-variable/vazirmatn";
import "./style.css";
import { BETTER, BUS, CAR, METRO, NEUTRAL, SPEED_STEPS, WORSE, css } from "./colors";
import {
  type Case, type Change, type City, type Interval, type Question, type Run, type Scenario,
  type Study, emptyScenario, hasServer, loadCity, loadRun, loadStudy, simulate,
} from "./data";
import {
  ASSUMPTIONS, MEASURES, QUESTIONS, SHOWN, clock, initialLang, lang, num, pick, setLang, t,
} from "./i18n";
import { CityMap, FLOW_STEPS, PEOPLE_STEPS, type Tool, type View } from "./map";
import { Ribbon } from "./ribbon";

type Attributes = Record<string, string | number | boolean | ((event: Event) => void)>;

function h<K extends keyof HTMLElementTagNameMap>(
  tag: K, attributes: Attributes = {}, ...children: (Node | string | null | false)[]
): HTMLElementTagNameMap[K] {
  const el = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes)) {
    if (typeof value === "function") el.addEventListener(name.slice(2), value);
    else if (value === true) el.setAttribute(name, "");
    else if (value !== false) el.setAttribute(name, String(value));
  }
  el.append(...children.filter((c): c is Node | string => c !== null && c !== false));
  return el;
}

/** The view that answers each question most directly. */
const FIRST_VIEW: Record<Question, View> = {
  metro: "people", school: "difference", service: "people", waiting: "people", closure: "difference",
};
const REPOSITORY = "https://github.com/omidiz/City-Brain";
const INSTALL = `git clone ${REPOSITORY}
cd City-Brain
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
(cd web && npm ci && npm run build)
citybrain serve`;
const DAY_SECONDS_PER_SECOND = 420;
const exact = (v: number): Interval => ({ mean: v, low: v, high: v });
const exactly = (c: Change<number>): Change<Interval> => ({
  scalars: Object.fromEntries(Object.entries(c.scalars).map(([k, v]) => [k, exact(v)])),
  homes_better: exact(c.homes_better), homes_worse: exact(c.homes_worse),
  by_income: c.by_income.map(exact), by_district: c.by_district.map(exact),
});

class App {
  private question: Question | "custom" = "metro";
  private current: Case;
  private run: Run;
  private view: View = "difference";
  private time = 8 * 3600;
  private playing = false;
  private lastFrame = 0;
  private draft: Scenario = emptyScenario();
  private customRun: Run | null = null;
  private tool: Tool = "road";
  private progress: number | null = null;
  private error = "";
  private request = 0;

  private panel = h("aside", { class: "panel" });
  private legend = h("div", { class: "legend" });
  private views = h("div", { class: "views", role: "group" });
  private playButton = h("button", { class: "play", onclick: () => this.toggle() });
  private clockFace = h("output", { class: "clock" });
  private ribbonTitle = h("p", { class: "ribbon-title" });
  private map: CityMap;
  private ribbon: Ribbon;

  constructor(
    root: HTMLElement, private city: City, private study: Study, private base: Run,
    private live: boolean,
  ) {
    this.current = study.cases[0];
    this.run = base;
    const tip = h("div", { class: "tip", hidden: true });
    const canvas = h("div", { class: "canvas" });
    const ribbonHost = h("div", { class: "ribbon-plot" });
    root.replaceChildren(
      this.panel,
      h("main", { class: "stage" },
        h("div", { class: "map" }, canvas, this.views, this.legend, tip),
        h("div", { class: "ribbon" },
          h("div", { class: "transport" }, this.playButton, this.clockFace),
          h("div", { class: "ribbon-body" }, this.ribbonTitle, ribbonHost)),
      ),
    );
    this.map = new CityMap(canvas, tip);
    this.map.setCity(city);
    this.map.onRoad = (road) => this.edit("closed_roads", road, 40);
    this.map.onNode = (node) => this.edit(
      this.tool === "station" ? "new_stations" : "service_centers", node,
      this.tool === "station" ? 4 : 6);
    this.ribbon = new Ribbon(ribbonHost, city);
    this.ribbon.onTime = (time) => { this.time = time; this.drawMap(); this.drawClock(); };
    this.ribbon.setTime(this.time);
    void this.choose(this.current);
  }

  // ---- actions -----------------------------------------------------------------------

  private async choose(next: Case): Promise<void> {
    const request = ++this.request;
    const opened = next.question !== this.question;
    if (opened || this.run === this.base) {
      this.view = this.playing ? "after" : FIRST_VIEW[next.question];
    }
    this.question = next.question;
    this.current = next;
    this.error = "";
    this.map.tool = null;
    this.draw();
    if (opened) this.showOpenQuestion();
    try {
      const run = await loadRun(next.id);
      if (request !== this.request) return;
      this.run = run;
    } catch {
      if (request !== this.request) return;
      this.error = t("loadFailed");
      this.run = this.base;
    }
    this.draw();
  }

  private openCustom(): void {
    this.request++;
    this.question = "custom";
    this.error = "";
    this.map.tool = this.live ? this.tool : null;
    this.run = this.customRun ?? this.base;
    if (!this.customRun) this.view = "before";
    this.draw();
    this.showOpenQuestion();
  }

  /** The question above it just collapsed, so the opened one may have moved out of sight. */
  private showOpenQuestion(): void {
    const open = this.panel.querySelector<HTMLElement>(".open");
    if (open) this.panel.scrollTop = open.offsetTop - this.panel.offsetTop;
  }

  private edit(field: "closed_roads" | "new_stations" | "service_centers", id: number, max: number): void {
    const list = this.draft[field];
    if (list.includes(id)) this.draft[field] = list.filter((x) => x !== id);
    else if (list.length < max) this.draft[field] = [...list, id];
    this.draw();
  }

  private async simulateDraft(): Promise<void> {
    const request = ++this.request;
    this.progress = 0;
    this.error = "";
    this.draw();
    try {
      const run = await simulate(this.draft, (share) => {
        this.progress = share;
        if (this.question === "custom") this.drawPanel();
      });
      this.customRun = run;
      if (request === this.request) {
        this.run = run;
        this.view = "difference";
      }
    } catch (error) {
      this.error = error instanceof Error ? error.message : String(error);
    }
    this.progress = null;
    this.draw();
  }

  private toggle(): void {
    this.playing = !this.playing;
    if (this.playing) {
      if (this.view === "difference" || this.view === "people") this.view = "after";
      this.lastFrame = performance.now();
      requestAnimationFrame((now) => this.tick(now));
    }
    this.draw();
  }

  private tick(now: number): void {
    if (!this.playing) return;
    const step = Math.min(now - this.lastFrame, 100) / 1000;
    this.lastFrame = now;
    this.time += step * DAY_SECONDS_PER_SECOND;
    if (this.time >= this.ribbon.end) this.time = this.ribbon.start;
    this.ribbon.setTime(this.time);
    this.drawClock();
    this.drawMap();
    requestAnimationFrame((next) => this.tick(next));
  }

  // ---- drawing -----------------------------------------------------------------------

  private draw(): void {
    document.title = `City Brain: ${this.question === "custom" ? t("custom") : pick(this.current.title)}`;
    this.drawPanel();
    this.drawViews();
    this.drawLegend();
    this.drawClock();
    this.ribbonTitle.textContent = t("ribbon");
    this.ribbon.set(this.base.delay, this.run === this.base ? null : this.run.delay);
    this.drawMap();
  }

  private drawMap(): void {
    const custom = this.question === "custom" && this.live;
    this.map.render({
      city: this.city, base: this.base, run: this.run, view: this.view, time: this.time,
      draft: custom ? {
        closed: new Set(this.draft.closed_roads), stations: new Set(this.draft.new_stations),
        centres: new Set(this.draft.service_centers),
      } : null,
    });
  }

  private drawClock(): void {
    this.clockFace.textContent = clock(this.time);
    const label = t(this.playing ? "pause" : "play");
    this.playButton.textContent = label;
    this.playButton.setAttribute("aria-pressed", String(this.playing));
  }

  private drawViews(): void {
    this.views.setAttribute("aria-label", t("mapView"));
    const same = this.run === this.base;
    this.views.replaceChildren(...(["before", "after", "difference", "people"] as View[]).map((view) =>
      h("button", {
        "aria-pressed": String(this.view === view), disabled: same && view !== "before",
        onclick: () => {
          this.view = view;
          if (view === "difference" || view === "people") this.playing = false;
          this.draw();
        },
      }, t(view))));
  }

  private drawLegend(): void {
    const swatches = (colors: string[], labels: string[]) =>
      h("div", { class: "scale" },
        h("div", { class: "swatches" }, ...colors.map((c) => h("i", { style: `background:${c}` }))),
        h("div", { class: "ends" }, ...labels.map((l) => h("span", {}, l))));
    const diverging = [...[...BETTER].reverse(), NEUTRAL, ...WORSE].map(css);
    if (this.view === "difference" || this.view === "people") {
      const steps = this.view === "people" ? PEOPLE_STEPS : FLOW_STEPS;
      this.legend.replaceChildren(...[
        h("p", {}, t(this.view === "people" ? "legendPeople" : "legendDiff")),
        swatches(diverging, [num(-steps[2], 0, true), num(0), num(steps[2], 0, true)]),
        this.view === "people" && h("p", { class: "fine-legend" }, t("legendGrey"))].filter((x) => x !== false));
      return;
    }
    const key = (color: string, label: string) =>
      h("span", { class: "key" }, h("i", { style: `background:${color}` }), label);
    this.legend.replaceChildren(
      h("p", {}, t("legendSlow")),
      swatches(SPEED_STEPS.map(css), t("legendSlowEnds").split("|")),
      h("p", { class: "keys" }, key(css(CAR), t("car")), key(css(BUS), t("bus")), key(css(METRO), t("metro"))));
  }

  private drawPanel(): void {
    const scroll = this.panel.scrollTop;
    const focus = document.activeElement?.id;
    const questions = (Object.keys(QUESTIONS) as Question[]).map((q) => this.questionItem(q));
    this.panel.replaceChildren(
      h("header", {},
        h("h1", {}, "City Brain"),
        h("button", {
          class: "quiet", lang: lang === "fa" ? "en" : "fa",
          onclick: () => { setLang(lang === "fa" ? "en" : "fa"); this.draw(); this.map.fit(this.city); },
        }, t("otherLang"))),
      h("p", { class: "tagline" }, t("tagline")),
      h("nav", { "aria-label": t("chooseQuestion") }, ...questions,
        h("section", { class: this.question === "custom" ? "question open" : "question" },
          h("h2", {}, h("button", {
            "aria-expanded": String(this.question === "custom"), id: "q-custom",
            onclick: () => this.openCustom(),
          }, t("custom"))),
          this.question === "custom" && this.customPanel())),
      h("footer", {}, h("button", { class: "quiet", onclick: () => this.showAssumptions() }, t("assumptions"))),
    );
    this.panel.scrollTop = scroll;
    if (focus) document.getElementById(focus)?.focus({ preventScroll: true });
  }

  private questionItem(question: Question): HTMLElement {
    const cases = this.study.cases.filter((c) => c.question === question);
    const open = this.question === question;
    return h("section", { class: open ? "question open" : "question" },
      h("h2", {}, h("button", {
        "aria-expanded": String(open), id: `q-${question}`,
        onclick: () => { if (!open) void this.choose(cases[0]); },
      }, pick(QUESTIONS[question]))),
      open && h("div", { class: "answer" },
        cases.length > 1 && h("div", { class: "cases" }, ...cases.map((c) =>
          h("button", {
            id: `case-${c.id}`, "aria-pressed": String(c.id === this.current.id),
            onclick: () => void this.choose(c),
          }, pick(c.title)))),
        cases.length === 1 && h("p", { class: "case-title" }, pick(this.current.title)),
        this.error ? h("p", { class: "error", role: "alert" }, this.error) : null,
        this.results(this.current.change, (k) => this.study.baseline[k].mean, question, false)));
  }

  private results(
    change: Change<Interval>, baseline: (key: string) => number, shown: Question | "custom", single: boolean,
  ): HTMLElement {
    return h("div", { class: "results" },
      this.verdict(change, single),
      h("table", {},
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, t("measure")),
          h("th", { scope: "col", class: "n" }, t("baseline")),
          h("th", { scope: "col", class: "n" }, t("change")))),
        h("tbody", {}, ...SHOWN[shown].map((key) => this.measureRow(key, baseline(key), change.scalars[key], single)))),
      this.bars(t("byIncome"), [t("low"), t("middle"), t("high")], change.by_income),
      this.bars(t("byDistrict"), this.city.districts.map(pick), change.by_district),
      h("p", { class: "fine" }, single ? t("oneRun") : t("manyRuns", num(this.study.seeds))));
  }

  private verdict(change: Change<Interval>, single: boolean): HTMLElement {
    const { mean, low, high } = change.scalars.person_cost;
    const range = `${num(Math.min(Math.abs(low), Math.abs(high)), 1)}${lang === "fa" ? " تا " : " to "}${num(Math.max(Math.abs(low), Math.abs(high)), 1)}`;
    const amount = num(Math.abs(mean), 1);
    const clear = low > 0 || high < 0;
    const text = !clear || Number(Math.abs(mean).toFixed(1)) === 0
      ? { en: "No clear change in the average person's travel burden.", fa: "بار سفر یک شهروند معمولی تغییر روشنی نمی‌کند." }
      : mean < 0
        ? { en: `The average person's day gets ${amount} minutes easier.`, fa: `روز یک شهروند معمولی ${amount} دقیقه سبک‌تر می‌شود.` }
        : { en: `The average person's day gets ${amount} minutes harder.`, fa: `روز یک شهروند معمولی ${amount} دقیقه سنگین‌تر می‌شود.` };
    const share = (v: Interval) => num(v.mean * 100);
    const detail = {
      en: `${clear && !single ? `Range ${range} minutes. ` : ""}Travel gets clearly easier around the homes of ${share(change.homes_better)}% of residents, and harder around ${share(change.homes_worse)}%.`,
      fa: `${clear && !single ? `بازه: ${range} دقیقه. ` : ""}سفر در اطراف خانه‌ی ${share(change.homes_better)}٪ ساکنان به‌روشنی آسان‌تر و در اطراف خانه‌ی ${share(change.homes_worse)}٪ سخت‌تر می‌شود.`,
    };
    return h("div", { class: "verdict" }, h("p", { class: "headline" }, pick(text)), h("p", {}, pick(detail)));
  }

  private measureRow(key: string, before: number, change: Interval, single: boolean): HTMLElement {
    const m = MEASURES[key];
    const value = (v: number, signed = false) => num(v * m.scale, m.digits, signed);
    const zero = Number((change.mean * m.scale).toFixed(m.digits)) === 0;
    const clear = !zero && (change.low > 0 || change.high < 0);
    const direction = Math.sign(change.mean) * m.good;
    const status = !clear ? "unclear" : direction > 0 ? "better" : direction < 0 ? "worse" : "changed";
    const range = single ? "" : `${value(change.low, true)}${lang === "fa" ? " تا " : " to "}${value(change.high, true)}`;
    return h("tr", { class: status },
      h("th", { scope: "row" }, pick(m.label), h("small", {}, pick(m.unit))),
      h("td", { class: "n" }, value(before)),
      h("td", { class: "n change" }, h("b", { dir: "ltr" }, value(change.mean, true)),
        h("small", {}, t(status)), range && h("small", { class: "range" }, range)));
  }

  private bars(title: string, labels: string[], values: Interval[]): HTMLElement {
    const reach = Math.max(...values.flatMap((v) => [Math.abs(v.low), Math.abs(v.high)]), 0.5);
    const at = (v: number) => 50 + (v / reach) * 48;
    return h("figure", {},
      h("figcaption", {}, title, h("small", {}, t("burdenUnit"))),
      ...values.map((v, i) => {
        const [from, to] = [Math.min(at(v.mean), 50), Math.max(at(v.mean), 50)];
        const clear = v.low > 0 || v.high < 0;
        return h("div", {
          class: "bar", title: `${labels[i]}: ${num(v.low, 1, true)} / ${num(v.mean, 1, true)} / ${num(v.high, 1, true)}`,
        },
          h("span", { class: "name" }, labels[i]),
          h("span", { class: "track", dir: "ltr" },
            h("i", { class: `fill ${v.mean < 0 ? "better" : "worse"}${clear ? "" : " faint"}`, style: `left:${from}%;width:${to - from}%` }),
            v.high > v.low && h("i", { class: "whisker", style: `left:${at(v.low)}%;width:${at(v.high) - at(v.low)}%` })),
          h("span", { class: "n", dir: "ltr" }, num(v.mean, 1, true)));
      }),
      h("div", { class: "bar poles", "aria-hidden": "true" }, h("span", { class: "name" }),
        h("span", { class: "track-label", dir: "ltr" }, h("span", {}, t("better")), h("span", {}, t("worse"))), h("span", {})));
  }

  // ---- custom scenario ---------------------------------------------------------------

  private customPanel(): HTMLElement {
    if (!this.live) {
      return h("div", { class: "answer" }, h("p", {}, t("needServer")),
        h("pre", { dir: "ltr", tabindex: "0" }, INSTALL),
        h("p", { class: "fine" }, t("thenOpen", "\u2066http://127.0.0.1:8000\u2069")),
        h("p", { class: "fine" }, h("a", { href: `${REPOSITORY}#try-it` }, t("fullGuide"))));
    }
    const d = this.draft, busy = this.progress !== null;
    const tools: [Exclude<Tool, null>, string, number][] = [
      ["road", t("toolRoad"), d.closed_roads.length],
      ["station", t("toolStation"), d.new_stations.length],
      ["centre", t("toolCentre"), d.service_centers.length],
    ];
    const empty = JSON.stringify(d) === JSON.stringify(emptyScenario());
    const slider = (id: string, label: string, value: number, min: number, max: number, step: number,
      show: (v: number) => string, set: (v: number) => void) => {
      const out = h("output", {}, show(value));
      const input = h("input", {
        id, type: "range", min, max, step, value, disabled: busy,
        oninput: () => { out.textContent = show(Number(input.value)); input.setAttribute("aria-valuetext", show(Number(input.value))); },
        onchange: () => { set(Number(input.value)); this.draw(); },
      });
      input.setAttribute("aria-valuetext", show(value));
      return h("div", { class: "slider" }, h("label", { for: id }, label), out, input);
    };
    return h("div", { class: "answer custom" },
      h("div", { class: "cases" }, ...tools.map(([tool, label, count]) =>
        h("button", {
          id: `tool-${tool}`, "aria-pressed": String(this.tool === tool), disabled: busy,
          onclick: () => { this.tool = this.map.tool = tool; this.draw(); },
        }, label, count > 0 && h("b", {}, num(count))))),
      h("p", { class: "hint" }, t(this.tool === "road" ? "hintRoad" : "hintNode")),
      slider("school", t("schoolStart"), d.school_shift_min, -60, 60, 15,
        (v) => clock(8 * 3600 + v * 60), (v) => { this.draft.school_shift_min = v; }),
      h("h3", {}, t("frequency")),
      ...this.city.lines.map((line) => slider(
        `line-${line.id}`, line.mode === "metro" ? t("metroLine") : t("busLine", num(Number(line.id.slice(1)))),
        d.headways_min[line.id] ?? line.headway_min, 2, 20, 1, (v) => t("everyMin", num(v)),
        (v) => {
          const { [line.id]: _, ...rest } = this.draft.headways_min;
          this.draft.headways_min = v === line.headway_min ? rest : { ...rest, [line.id]: v };
        })),
      h("div", { class: "actions" },
        h("button", { class: "primary", id: "simulate", disabled: busy || empty, onclick: () => void this.simulateDraft() },
          busy ? (this.progress! > 0 ? `${t("running")} ${num(this.progress! * 100)}%` : t("preparing")) : t("run")),
        h("button", {
          class: "quiet", disabled: busy || empty,
          onclick: () => { this.draft = emptyScenario(); this.customRun = null; this.openCustom(); },
        }, t("clear"))),
      this.error ? h("p", { class: "error", role: "alert" }, this.error) : null,
      this.customRun && !busy
        ? this.results(exactly(this.customRun.change), (k) => this.base.metrics[k], "custom", true) : null);
  }

  private showAssumptions(): void {
    const dialog = h("dialog", { onclose: () => dialog.remove() },
      h("h2", {}, t("assumptions")),
      h("ul", {}, ...ASSUMPTIONS.map((a) => h("li", {}, pick(a)))),
      h("button", { class: "primary", onclick: () => dialog.close() }, t("close")));
    document.body.append(dialog);
    dialog.showModal();
  }
}

setLang(initialLang());
const root = document.getElementById("app")!;
Promise.all([loadCity(), loadStudy(), loadRun("baseline"), hasServer()])
  .then(([city, study, base, live]) => new App(root, city, study, base, live))
  .catch((error) => {
    console.error(error);
    root.replaceChildren(h("p", { class: "error fatal", role: "alert" }, t("loadFailed")));
  });

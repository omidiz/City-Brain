import type { City } from "./data";
import { clock, num, t } from "./i18n";

const NS = "http://www.w3.org/2000/svg";
const TOP = 22, BOTTOM = 20;

/** The day at a glance: queueing over time, before and after. It is also the time control. */
export class Ribbon {
  private svg = document.createElementNS(NS, "svg");
  private input = document.createElement("input");
  private before: number[] = [];
  private after: number[] | null = null;
  time = 8 * 3600;
  onTime: (time: number) => void = () => {};

  constructor(private host: HTMLElement, private city: City) {
    this.svg.setAttribute("aria-hidden", "true");
    Object.assign(this.input, {
      type: "range", min: String(this.start), max: String(this.end - 1), step: "60",
    });
    this.input.addEventListener("input", () => {
      this.time = Number(this.input.value);
      this.draw();
      this.onTime(this.time);
    });
    host.append(this.svg, this.input);
    new ResizeObserver(() => this.draw()).observe(host);
  }

  get start(): number { return this.city.first_hour * 3600; }
  get end(): number { return this.city.last_hour * 3600; }

  set(before: number[], after: number[] | null): void {
    this.before = before;
    this.after = after;
    this.draw();
  }

  setTime(time: number): void {
    this.time = time;
    this.draw();
  }

  draw(): void {
    const w = this.host.clientWidth, h = this.host.clientHeight;
    if (!w || !this.before.length) return;
    const top = Math.max(...this.before, ...(this.after ?? []), 1) * 1.05;
    const x = (time: number) => ((time - this.start) / (this.end - this.start)) * w;
    const y = (value: number) => h - BOTTOM - (value / top) * (h - TOP - BOTTOM);
    const slot = this.city.slot_seconds;
    const line = (values: number[]) =>
      values.map((v, i) => `${i ? "L" : "M"}${x(this.start + (i + 0.5) * slot).toFixed(1)},${y(v).toFixed(1)}`).join("");
    const area = (values: number[]) =>
      `${line(values)}L${x(this.end - slot / 2)},${h - BOTTOM}L${x(this.start + slot / 2)},${h - BOTTOM}Z`;
    const every = w < 560 ? 3 : 1;
    let ticks = "";
    for (let hour = this.city.first_hour + 1; hour < this.city.last_hour; hour++) {
      if (hour % every) continue;
      const at = x(hour * 3600);
      ticks += `<line x1="${at}" x2="${at}" y1="${h - BOTTOM}" y2="${h - BOTTOM + 4}" class="tick"/>`
        + `<text x="${at}" y="${h - 4}" class="hour">${num(hour)}</text>`;
    }
    const now = x(this.time);
    const index = Math.min(Math.floor((this.time - this.start) / slot), this.before.length - 1);
    const dot = (values: number[], name: string) =>
      `<circle cx="${now}" cy="${y(values[index])}" r="4" class="${name}"/>`;
    const values = this.after && this.after !== this.before
      ? `${t("before")} ${num(this.before[index])}, ${t("after")} ${num(this.after[index])}`
      : num(this.before[index]);
    const right = now > w - 190;
    // In right-to-left text, "start" is the right-hand end.
    const anchorEnd = right !== (document.documentElement.dir === "rtl");
    this.svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    this.svg.innerHTML = `
      <line x1="0" x2="${w}" y1="${h - BOTTOM}" y2="${h - BOTTOM}" class="axis"/>${ticks}
      <path d="${area(this.before)}" class="area"/>
      <path d="${line(this.before)}" class="line before"/>
      ${this.after ? `<path d="${line(this.after)}" class="line after"/>` : ""}
      <line x1="${now}" x2="${now}" y1="4" y2="${h - BOTTOM}" class="now"/>
      ${dot(this.before, "dot before")}${this.after ? dot(this.after, "dot after") : ""}
      <text x="${now + (right ? -8 : 8)}" y="14" class="reading ${anchorEnd ? "end" : ""}" direction="${document.documentElement.dir}">${values}</text>`;
    this.input.value = String(this.time);
    this.input.setAttribute("aria-label", t("timeOfDay"));
    this.input.setAttribute("aria-valuetext", `${clock(this.time)}, ${t("ribbon")}: ${values}`);
  }
}

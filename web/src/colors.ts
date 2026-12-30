export type Rgb = [number, number, number];

const hex = (h: string): Rgb => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)) as Rgb;

const FREE = hex("#a9b4ba");
/** One hue, light to dark: the slower the traffic, the darker. */
const SLOW = ["#f3b48b", "#ee8a4c", "#d9601c", "#a93f0c", "#742706"].map(hex);
export const WORSE = ["#efb3ae", "#dd6f69", "#b5302f"].map(hex);
export const BETTER = ["#a9cbf0", "#5796dc", "#1b5fae"].map(hex);
export const NEUTRAL: Rgb = hex("#c3cacd");
export const METRO = hex("#6a4ce2");
export const BUS = hex("#00876c");
export const CAR = hex("#22303b");

export const css = (c: Rgb) => `rgb(${c.join(",")})`;

/** speed: percent of free-flow speed */
export function speedColor(speed: number): Rgb {
  if (speed > 90) return FREE;
  if (speed > 75) return SLOW[0];
  if (speed > 60) return SLOW[1];
  if (speed > 45) return SLOW[2];
  if (speed > 30) return SLOW[3];
  return SLOW[4];
}
export const SPEED_STEPS = [...SLOW].reverse().concat([FREE]);

/** steps: three increasing thresholds; positive values are drawn as `WORSE` */
export function divergingColor(value: number, steps: [number, number, number]): Rgb {
  const size = Math.abs(value);
  if (size < steps[0]) return NEUTRAL;
  const arm = value > 0 ? WORSE : BETTER;
  return size < steps[1] ? arm[0] : size < steps[2] ? arm[1] : arm[2];
}

// Take the README's pictures from the running app. Needs Playwright and ffmpeg:
//   citybrain serve &
//   node scripts/screenshots.mjs [http://127.0.0.1:8000/ [animation stills custom social]]
import { execFileSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { join } from "node:path";

const { chromium } = createRequire(import.meta.url)("playwright");
const url = `${process.argv[2] ?? "http://127.0.0.1:8000/"}?lang=en`;
const out = new URL("../docs/images/", import.meta.url).pathname;
const frames = mkdtempSync(join(tmpdir(), "city-brain-"));
const VIEW = { before: 1, after: 2, difference: 3, people: 4 };

const browser = await chromium.launch({
  args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
});

async function open(width, height, scale) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale });
  await page.goto(url);
  await page.waitForSelector("table");
  return page;
}
const settle = (page, ms = 1200) => page.waitForTimeout(ms);
const show = (page, view) => page.click(`.views button:nth-child(${VIEW[view]})`);
const ask = async (page, question) => {
  await page.click(`#q-${question}`);
  await settle(page);
};
const setTime = (page, seconds) => page.evaluate((time) => {
  const input = document.querySelector(".ribbon-plot input");
  input.value = String(time);
  input.dispatchEvent(new Event("input"));
  return new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
}, seconds);

/** The same morning before and after the closure, side by side. */
async function animation() {
  const count = 60, from = 6.75 * 3600, to = 9.5 * 3600;
  await Promise.all(["before", "after"].map(async (view) => {
    const page = await open(640, 900, 1);
    await page.addStyleTag({ content: ".panel, .maplibregl-ctrl, .ribbon button { display: none !important }" });
    await page.evaluate(() => document.querySelector("#q-closure").click());
    await settle(page);
    await show(page, view);
    await page.mouse.move(0, 0);
    await settle(page);
    const clip = await page.locator(".stage").boundingBox();
    for (let i = 0; i < count; i++) {
      await setTime(page, Math.round((from + ((to - from) * i) / count) / 60) * 60);
      await page.screenshot({ path: `${frames}/${view}-${String(i).padStart(3, "0")}.png`, clip });
    }
    await page.close();
  }));
  execFileSync("ffmpeg", [
    "-y", "-loglevel", "error",
    "-framerate", "10", "-i", `${frames}/before-%03d.png`,
    "-framerate", "10", "-i", `${frames}/after-%03d.png`,
    "-filter_complex",
    "[0]pad=iw+8:ih:0:0:white[a];[a][1]hstack,scale=1080:-1:flags=lanczos,split[x][y];"
      + "[x]palettegen=max_colors=96:stats_mode=diff[p];[y][p]paletteuse=dither=none:diff_mode=rectangle",
    `${out}demo.gif`,
  ]);
}

async function stills() {
  const page = await open(1440, 900, 2);
  await ask(page, "closure");
  await show(page, "people");
  await page.mouse.move(0, 0);
  await settle(page);
  await page.screenshot({ path: `${out}who-gains.png` });
  await ask(page, "school");
  await page.click("#case-school-earlier-60");
  await show(page, "difference");
  await page.mouse.move(0, 0);
  await settle(page);
  await page.screenshot({ path: `${out}difference.png` });
  await page.close();
}

async function custom() {
  const page = await open(1440, 900, 2);
  await ask(page, "custom");
  const map = await page.locator(".canvas").boundingBox();
  await page.mouse.click(map.x + 716, map.y + 210); // the north bridge
  await page.locator("#school").focus();
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  await page.click("#simulate");
  await page.waitForSelector(".custom .results", { timeout: 180_000 });
  await page.mouse.move(0, 0);
  await settle(page);
  await page.screenshot({ path: `${out}custom.png` });
  await page.close();
}

async function social() {
  const app = await open(1440, 900, 1);
  await ask(app, "closure");
  await show(app, "people");
  await app.addStyleTag({ content: ".views, .legend, .maplibregl-ctrl { display: none !important }" });
  await app.mouse.move(0, 0);
  await settle(app);
  const picture = (await app.locator(".canvas").screenshot()).toString("base64");
  await app.close();
  const page = await browser.newPage({ viewport: { width: 1280, height: 640 } });
  await page.goto(url); // for the fonts
  await page.waitForSelector("table");
  await page.evaluate((data) => {
    document.body.innerHTML = `<div style="height:640px;overflow:hidden;background:#174a7c;color:#fff;
      display:grid;grid-template-columns:560px 1fr;align-items:center">
      <div style="padding:0 40px 0 64px"><div style="font-size:84px;font-weight:800;line-height:1;
      letter-spacing:-.02em">City Brain</div><div style="font-size:33px;line-height:1.35;margin-top:24px">
      Change one thing in a simulated city of 100,000 people. See who gains and who loses.</div></div>
      <div style="height:640px;overflow:hidden;position:relative"><img src="data:image/png;base64,${data}"
      style="position:absolute;height:640px;max-width:none;right:0"></div></div>`;
    return document.querySelector("img").decode();
  }, picture);
  await page.screenshot({ path: `${out}social.png` });
  await page.close();
}

const jobs = { animation, stills, custom, social };
try {
  // Name one or more jobs after the address to redo only those.
  for (const job of process.argv.length > 3 ? process.argv.slice(3) : Object.keys(jobs)) {
    await jobs[job]();
  }
} finally {
  await browser.close();
  rmSync(frames, { recursive: true });
}

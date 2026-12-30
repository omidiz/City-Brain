# City Brain

**What happens to a city when you change one thing?** An agent-based simulator that tests transport
decisions on 100,000 simulated residents and shows who gains, who loses, and how sure we can be.

[![CI](https://github.com/omidiz/City-Brain/actions/workflows/ci.yml/badge.svg)](https://github.com/omidiz/City-Brain/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-174a7c)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-174a7c)](LICENSE)

### [Open the live demo](https://omidiz.github.io/City-Brain/?lang=en) &nbsp;|&nbsp; [نسخه‌ی فارسی](https://omidiz.github.io/City-Brain/?lang=fa)

![The same morning before and after the middle bridge closes](docs/images/demo.gif)

*The same morning, before (left) and after (right) the middle bridge closes. Darker streets are
slower.*

## In short

- **Question:** what do a metro station, a school start time, a service centre, a bus timetable or a
  closed bridge change, and for whom?
- **Approach:** 20,000 agents, each standing for five people, choose how, when and which way to
  travel, and adapt day by day. Every scenario is compared with the same city left alone.
- **Finding:** averages hide who pays. Closing one bridge costs the average person about 4 minutes a
  day, but 7 to 9 minutes east of the river and under 1 minute west of it.
- **Evidence:** 95% confidence intervals over five populations, a placebo test, and checks against
  cases with known answers.

The city is invented, so these are results about a model, not predictions for a real place. The
project is about simulation, experiment design and optimisation; it contains no trained
machine-learning model.

## What it found

![Change in travel burden for each scenario, with 95% intervals](docs/images/effects.png)

*Travel burden* is the daily cost of travel in minutes: time, with walking and waiting counted
double, plus money converted to time.

- **A small shift can backfire.** Starting school 30 minutes later cuts the total time lost in queues
  but makes the worst hour worse, probably because the school run then meets the peak of the commute.
  Shifting by a full hour improves both.
- **The benefit is not evenly spread.** The metro extension helps lower-income households most
  (−2.2 minutes, against −0.3 for higher-income ones).
- **Better on average can still hurt.** The best bus timetable cuts waiting with the same 32 buses,
  yet leaves more people behind at the stop because some buses are now fuller.

<details>
<summary>All numbers</summary>

| Change | Travel burden, min per person per day | 95% interval | Also |
|---|---|---|---|
| Extend the metro to Millbrook | −1.1 | −1.2 to −1.1 | Millbrook gains 4.4 min |
| School 60 min earlier | −1.9 | −2.1 to −1.7 | 1,417 fewer hours lost in queues, out of 4,057 |
| School 30 min earlier | −0.3 | −0.5 to 0.0 | No clear effect |
| School 30 min later | −0.5 | −0.6 to −0.5 | Fewer queue hours in total, but 255 more in the worst hour |
| School 60 min later | −1.5 | −1.7 to −1.4 | 1,005 fewer hours lost in queues |
| New service centre, best site | −2.7 | −2.9 to −2.6 | A visit takes 7.2 min less |
| New service centre, second site | −2.1 | −2.3 to −1.9 |  |
| New service centre, third site | −2.6 | −2.7 to −2.5 |  |
| Two new service centres | −3.2 | −3.3 to −3.0 |  |
| Reassign the same buses, best plan | −0.6 | −0.7 to −0.5 | 0.3 min less waiting per trip, 1,437 more people left behind |
| Reassign the same buses, second plan | −0.6 | −0.7 to −0.5 |  |
| Reassign the same buses, third plan | −0.5 | −0.6 to −0.4 |  |
| Close the middle bridge | +3.8 | +3.3 to +4.3 | Eastern districts lose 7 to 9 min, western ones under 1 |
| Close the south bridge | +4.8 | +4.4 to +5.2 | Millbrook loses 12.8 min |

Intervals cover who lives in the city. They do not cover uncertainty in the model's parameters.

</details>

## Can you trust the comparison?

A simulation will always produce a number. Most of the work went into finding out which numbers mean
something.

**A placebo changed what the project reports.** I compared the city with itself, changing nothing but
the random draws. Counting individual winners and losers found plenty of both, so that count is
noise. Averages and home locations passed the test, so those are what the map and the tables show.

![Counting people finds winners and losers even when nothing changed](docs/images/placebo.png)

With nothing changed, 13% of people still look better off and 13% worse off, because everyone's days
vary. Counting home locations that move clearly beyond that noise flags only about 1% each way. For a
real change it flags 31% as better off. The placebo's average change is +0.07 minutes, with an interval
of −0.03 to +0.17 that includes zero.

**Other safeguards**

- **Paired comparison:** both sides start from the same settled city and face the same random draws.
  An empty scenario changes exactly nothing, and a test enforces it.
- **Separate populations:** the optimiser sees one population. Its advice is judged on five others.
- **Known answers:** queueing delay matches the analytic formula within 1%, competing routes end up
  equally fast, and both optimisers agree with brute force on small cases.

[docs/model.md](docs/model.md) lists every assumption, check and known limit.

## How it works

```mermaid
flowchart LR
    A[Residents and<br>their day plans] --> B[Choose mode,<br>route and departure]
    B --> C[Simulate one day<br>of traffic and transit]
    C --> D[Learn travel and<br>waiting times]
    D -->|some people reconsider| B
    C --> E[Compare with<br>the baseline]
    F[OR-Tools proposes<br>sites and timetables] --> B
    E --> G[Map and intervals]
```

- **Traffic** is a queue model: streets fill up, and queues spill back into the streets behind them.
- **Transit** has limited room, so people can be left behind, and buses get stuck in traffic.
- **Choices** follow a logit model with frozen individual tastes, so the same person can be compared
  before and after.
- **Speed:** the engine is compiled with Numba. A full scenario, 30 simulated days of 45,000 trips
  each, takes about 7 seconds on 4 cores.

## A tour of the map

| Where traffic moves | Who gains and who loses |
|---|---|
| ![Difference view for an earlier school start](docs/images/difference.png) | ![Who gains view for a closed bridge](docs/images/who-gains.png) |
| School an hour earlier: blue streets carry fewer cars at 8:00, red ones more. | A closed bridge: nearly all of the cost falls on one side of the river. |

Run it locally and you can also draw your own scenario on the map:

![A custom scenario with a closed bridge and a later school start](docs/images/custom.png)

## Run it

You need Python 3.12 or newer and Node 22.

```bash
git clone https://github.com/omidiz/City-Brain
cd City-Brain
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
(cd web && npm ci && npm run build)
citybrain serve
```

Then open <http://127.0.0.1:8000>. The first simulation also prepares the baseline, so it takes
longer than the next ones.

<details>
<summary>Windows (PowerShell)</summary>

```powershell
git clone https://github.com/omidiz/City-Brain
cd City-Brain
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
cd web; npm ci; npm run build; cd ..
citybrain serve
```

</details>

<details>
<summary>Command line, tests and figures</summary>

```bash
citybrain run '{"school_shift_min": 30}'   # one scenario against the baseline
citybrain study                            # all five questions, five populations
citybrain placebo                          # how much would we report if nothing changed?
citybrain export                           # rebuild the data of the online demo
```

```bash
pip install -e ".[dev,figures]"
pytest -n 4
ruff check .
python scripts/figures.py                  # redraw the charts on this page
```

The *Publish demo* workflow puts the static demo on GitHub Pages when started by hand.

</details>

## Repository

```
src/citybrain/
  city/         streets, land use, transit lines, residents
  simulation/   one day of traffic and transit, routing, choices, learning
  analysis/     metrics, paired experiments, the five questions, the placebo
  optimize/     service-centre sites (p-median) and bus headways (CP-SAT)
  app/          HTTP API and map data
web/            interactive map in English and Persian
tests/          analytic, brute-force and whole-model checks
results/        published study and placebo results
scripts/        charts and screenshots for this page
docs/           how the model works
```

**Built with** Python, NumPy, Numba, SciPy, NetworkX, OR-Tools, Pydantic and FastAPI; TypeScript,
deck.gl, MapLibre and Vite; pytest, Ruff and GitHub Actions.

## Limits and next steps

Trips are fixed, so induced demand is missing. Homes and jobs do not move, and parameters are
plausible assumptions rather than estimates. Next, in order:

1. A real city from OpenStreetMap and transit timetables, calibrated against traffic counts
2. A cross-check with SUMO or MATSim
3. A learned surrogate for near-instant answers, and learned bus control judged against the
   optimised timetables above

## Author

Hossein Omidi, [@omidiz](https://github.com/omidiz). Released under the [MIT License](LICENSE).

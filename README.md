# City Brain

Change one thing in a simulated city, such as a metro station, a school start time or a closed
bridge, and see who gains and who loses.

**[Open the demo](https://omidiz.github.io/City-Brain/?lang=en)** or
[نسخه‌ی فارسی](https://omidiz.github.io/City-Brain/?lang=fa)

![Closing the middle bridge](docs/closure.png)

20,000 simulated people live in an invented city of 100,000. They go to work, take children to
school, shop, and choose between walking, driving and transit. When something changes, they adapt
day by day until things settle. City Brain then compares the city before and after, by
neighbourhood and by income.

**The city is invented.** Results show how this model behaves. They are not predictions for a real
place.

## What it found

Averages over five simulated populations, with 95% confidence intervals. *Travel burden* is the
daily cost of travel per person in minutes: time, with walking and waiting counted double, plus
money converted to time. The baseline is 69 minutes.

| Question | Change | Travel burden, min per person per day | Also |
|---|---|---|---|
| New metro station? | Extend the line to Millbrook | −1.1 (−1.2 to −1.1) | Millbrook gains 4.4 min. Lower-income households gain most |
| Another school start? | 60 min earlier | −1.9 (−2.1 to −1.7) | 1,417 fewer hours lost in queues, out of 4,057 |
| | 60 min later | −1.5 (−1.7 to −1.4) | 1,005 fewer hours |
| | 30 min later | −0.5 (−0.6 to −0.5) | Fewer hours in total, but the worst hour gets **worse** |
| Best service site? | One centre at the eastern metro terminus | −2.7 (−2.9 to −2.6) | A visit takes 7.2 min less |
| Less waiting, same 32 buses? | Move buses from line 2 to line 4 and others | −0.6 (−0.7 to −0.5) | 0.3 min less waiting per trip, but **more** people left behind by full buses |
| A bridge closes? | Middle bridge | +3.8 (+3.3 to +4.3) | Eastern districts lose 7 to 9 min, western ones under 1 |
| | South bridge | +4.8 (+4.4 to +5.2) | Millbrook loses 12.8 min |

Three things stood out:

- **Small school shifts can backfire.** Starting 30 minutes later makes the worst hour worse,
  probably because the school run then meets the peak of the commute. A full hour avoids that.
- **Averages hide who pays.** Closing a bridge costs the average person about 4 minutes, but nearly
  all of it falls on one side of the river.
- **The optimiser's first choice held up** in the simulation for both the service centre and the
  buses, although the three bus plans are too close to tell apart.

## Try it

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

On Windows, use PowerShell:

```powershell
git clone https://github.com/omidiz/City-Brain
cd City-Brain
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
cd web; npm ci; npm run build; cd ..
citybrain serve
```

Open <http://127.0.0.1:8000>. The five prepared questions load at once. **Try your own change**
lets you close streets, add stations and service centres, move the school day and change how often
buses run. The first simulation also prepares the baseline, so it takes longer than the next ones.

The interface is available in English and Persian.

### Command line

```bash
citybrain run '{"school_shift_min": 30}'   # one scenario against the baseline
citybrain study                            # all five questions, five populations
citybrain export                           # rebuild the data of the static demo
```

### Publish the demo

The prepared scenarios work without a server. Enable GitHub Pages with *GitHub Actions* as its
source, then run the *Publish demo* workflow by hand.

## How it works

```
day plans → choose mode, route, departure → simulate one day
     ↑                                            ↓
     └── some people reconsider ←── learn travel and waiting times
```

- **Traffic:** a queue model in which streets fill up and queues spill back
- **Transit:** vehicles with limited room, and buses that get stuck in traffic
- **Fair comparison:** both sides start from the same settled city and face the same random draws,
  so an empty scenario changes exactly nothing
- **Optimisation:** OR-Tools proposes sites and timetables, and the simulation judges them

[docs/model.md](docs/model.md) covers the assumptions, the checks and the known limits.

| Path | Contents |
|---|---|
| `src/citybrain/network.py`, `population.py` | the city and its people |
| `src/citybrain/engine.py`, `transit.py`, `routing.py` | one simulated day |
| `src/citybrain/learning.py`, `choice.py` | how people adapt |
| `src/citybrain/experiments.py`, `study.py`, `optimize/` | comparisons, the five questions, advice |
| `src/citybrain/api.py`, `export.py` | HTTP API and map data |
| `web/` | the map (TypeScript, MapLibre, deck.gl) |

## Tests

```bash
pip install -e ".[dev]"
pytest -n 4
ruff check .
```

The engine is checked against cases with known answers: a queueing formula, equal travel times on
competing routes, and brute-force optimisation.

## Next

1. A real city from OpenStreetMap and GTFS, calibrated against traffic counts
2. A cross-check with SUMO or MATSim
3. Learned control of buses or signals, judged against the fixed timetables used here

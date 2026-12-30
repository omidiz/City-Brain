# City Brain

Change one thing in a simulated city, such as a metro station, a school start time or a closed
bridge, and see who gains and who loses.

![Closing the middle bridge](docs/closure.png)

20,000 simulated people live in an invented city of 100,000. They go to work, take children to
school, shop, and choose between walking, driving and transit. When something changes, they adapt
day by day until things settle. City Brain then compares the city before and after, by
neighbourhood and by income.

**The city is invented.** Results show how this model behaves. They are not predictions for a real
place.

## What it found

<!-- results -->

## Try it

You need Python 3.12 or newer and Node 22.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
(cd web && npm ci && npm run build)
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
pytest -n 4
ruff check .
```

The engine is checked against cases with known answers: a queueing formula, equal travel times on
competing routes, and brute-force optimisation.

## Next

1. A real city from OpenStreetMap and GTFS, calibrated against traffic counts
2. A cross-check with SUMO or MATSim
3. Learned control of buses or signals, judged against the fixed timetables used here

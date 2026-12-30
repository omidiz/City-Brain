"""Command line: `citybrain run | study | placebo | export | serve`."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .scenario import Scenario


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", "utf-8")


def cmd_run(args) -> None:
    from .analysis.experiments import baseline_run, run_scenario
    from .analysis.metrics import compare

    text = Path(args.scenario[1:]).read_text() if args.scenario.startswith("@") else args.scenario
    scenario = Scenario.model_validate_json(text)
    base, run = baseline_run(), run_scenario(scenario)
    change = compare(run.model, base.outcome, run.outcome)
    print(f"{'':22}{'baseline':>12}{'scenario':>12}{'change':>12}")
    for key, value in run.outcome.scalars.items():
        before = base.outcome.scalars[key]
        print(f"{key:22}{before:12.3f}{value:12.3f}{change['scalars'][key]:+12.3f}")
    print(f"residents whose area clearly gains: {change['homes_better']:.1%}, "
          f"loses: {change['homes_worse']:.1%}")


def cmd_study(args) -> None:
    from .analysis.study import run_study

    study = run_study(args.seeds)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(study, ensure_ascii=False, indent=1) + "\n", "utf-8")
    keys = ("person_cost", "car_delay_h", "wait_time", "service_time", "metro_riders")
    print(f"{'':22}" + "".join(f"{k:>26}" for k in keys))
    for case in study["cases"]:
        cells = (case["change"]["scalars"][k] for k in keys)
        row = "".join(f"{c['mean']:+10.2f} [{c['low']:+6.1f},{c['high']:+6.1f}]" for c in cells)
        print(f"{case['id']:22}{row}")


def cmd_placebo(args) -> None:
    from .analysis.placebo import run_placebo

    result = run_placebo(args.seeds)
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    for arm in ("placebo", "scenario"):
        print(arm)
        for key, v in result[arm].items():
            print(f"  {key:20}{v['mean']:+9.4f} [{v['low']:+.4f}, {v['high']:+.4f}]")


def cmd_export(args) -> None:
    from .analysis.experiments import baseline_run
    from .app.export import city_payload, run_payload, simulate_payload

    out, study = Path(args.output), json.loads(Path(args.study).read_text("utf-8"))
    base = baseline_run()
    _write(out / "city.json", city_payload(base.model.city))
    _write(out / "study.json", study)
    _write(out / "runs" / "baseline.json", run_payload(base, base))
    for case in study["cases"]:
        scenario = Scenario.model_validate(case["scenario"])
        _write(out / "runs" / f"{case['id']}.json", simulate_payload(scenario))
        print("exported", case["id"])


def cmd_serve(args) -> None:
    import uvicorn

    uvicorn.run("citybrain.app.api:app", host=args.host, port=args.port)


def main() -> None:
    parser = argparse.ArgumentParser(prog="citybrain", description=__doc__)
    sub = parser.add_subparsers(required=True)
    p = sub.add_parser("run", help="simulate one scenario and compare it with the baseline")
    p.add_argument("scenario", help="scenario as JSON, or @file.json")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("study", help="answer the five questions, with confidence intervals")
    p.add_argument("--seeds", type=int, default=5)
    p.add_argument("-o", "--output", default="results/study.json")
    p.set_defaults(func=cmd_study)
    p = sub.add_parser("placebo", help="compare the city with itself to see how much is noise")
    p.add_argument("--seeds", type=int, default=5)
    p.add_argument("-o", "--output", default="results/placebo.json")
    p.set_defaults(func=cmd_placebo)
    p = sub.add_parser("export", help="precompute the data of the static demo")
    p.add_argument("--study", default="results/study.json")
    p.add_argument("-o", "--output", default="web/public/data")
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("serve", help="run the API and the web app")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.set_defaults(func=cmd_serve)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()

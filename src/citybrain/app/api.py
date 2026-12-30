"""HTTP API for running custom scenarios. Also serves the built web app if there is one."""

from __future__ import annotations

import os
import threading
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.staticfiles import StaticFiles

from ..analysis.experiments import ADAPT_DAYS, baseline_run
from ..city.network import ScenarioError, synthetic_city
from ..scenario import Scenario
from .export import city_payload, simulate_payload

MAX_WAITING, MAX_KEPT = 4, 24
WEB = Path(os.environ.get("CITYBRAIN_WEB", Path(__file__).parents[3] / "web" / "dist"))

app = FastAPI(title="City Brain")
app.add_middleware(GZipMiddleware, minimum_size=2000)
city = synthetic_city()
# One worker: a simulation already uses every core.
worker = ThreadPoolExecutor(max_workers=1)
lock = threading.Lock()
jobs: OrderedDict[str, dict] = OrderedDict()
by_key: dict[str, str] = {}


def _work(job: dict, scenario: Scenario) -> None:
    def progress(day: int, _gap: float) -> None:
        job["progress"] = day / ADAPT_DAYS

    try:
        job["status"] = "running"
        baseline_run()  # slow the first time only
        job["result"] = simulate_payload(scenario, progress)
        job["status"] = "done"
    except Exception as error:
        job["status"], job["error"] = "failed", "The simulation failed"
        with lock:
            by_key.pop(job["key"], None)
        raise error


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/city")
def get_city() -> dict:
    return city_payload(city)


@app.post("/api/runs", status_code=202)
def start_run(scenario: Scenario) -> dict:
    try:
        city.apply(scenario)
    except ScenarioError as error:
        raise HTTPException(422, str(error)) from error
    key = scenario.key()
    with lock:
        if key in by_key:
            return {"id": by_key[key]}
        if sum(j["status"] in ("waiting", "running") for j in jobs.values()) >= MAX_WAITING:
            raise HTTPException(429, "Too many simulations are waiting; try again shortly")
        run_id = uuid.uuid4().hex
        job = {"key": key, "status": "waiting", "progress": 0.0, "result": None, "error": None}
        jobs[run_id], by_key[key] = job, run_id
        finished = [k for k, j in jobs.items() if j["status"] in ("done", "failed")]
        for old in finished[: max(len(jobs) - MAX_KEPT, 0)]:
            gone = jobs.pop(old)
            if by_key.get(gone["key"]) == old:
                del by_key[gone["key"]]
    worker.submit(_work, job, scenario)
    return {"id": run_id}


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    job = jobs.get(run_id)
    if job is None:
        raise HTTPException(404, "Unknown run")
    return {k: job[k] for k in ("status", "progress", "result", "error")}


if WEB.is_dir():
    app.mount("/", StaticFiles(directory=WEB, html=True), name="web")

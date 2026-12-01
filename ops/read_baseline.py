"""Measure a bounded employee read workload on a disposable restored database."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
import secrets
from threading import Barrier
import time

from acceptance import Session, new_employee, search
from snapshot import APP, ROOT, read_json


WORKERS = 8
READS_PER_WORKER = 20
INTERVAL = 1.0


def verify(config):
    if config["url"] != "http://127.0.0.1:4569" or config["postgres"]["database"] == read_json(APP / "config.json")["postgres"]["database"]:
        raise ValueError("并发验收只能在 4569 端口的专用还原库执行")
    credentials = read_json(ROOT / ".local/admin.json")
    admin = Session(config["url"]).login(credentials["username"], credentials["password"])
    suite = secrets.token_hex(3)
    employees = [new_employee(admin, f"reader-{suite}-{index}") for index in range(WORKERS)]
    barrier = Barrier(WORKERS)

    def read(index):
        employee = employees[index]
        measurements = []
        barrier.wait()
        start = time.monotonic()
        for turn in range(READS_PER_WORKER):
            remaining = start + turn * INTERVAL - time.monotonic()
            if remaining > 0:
                time.sleep(remaining)
            began = time.monotonic()
            route = "categories" if (turn + index) % 2 == 0 else "search"
            error = None
            try:
                if route == "categories":
                    boards = employee.call("GET", "/api/categories")["categories"]
                    assert any(item["name"] == "综合讨论" for item in boards)
                    assert all(item["name"] != "研发工作区" for item in boards)
                else:
                    assert search(employee, "项目复盘")["matchCount"] > 0
            except (OSError, AssertionError, ValueError, KeyError) as exc:
                error = type(exc).__name__
            measurements.append((route, (time.monotonic() - began) * 1000, error))
        return start, time.monotonic(), measurements

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        runs = list(pool.map(read, range(WORKERS)))
    elapsed = max(run[1] for run in runs) - min(run[0] for run in runs)
    measurements = [sample for run in runs for sample in run[2]]
    summary = {"workers": WORKERS, "seconds": round(elapsed, 2), "requests": len(measurements)}
    for name in ("all", "categories", "search"):
        subset = [r for r in measurements if name == "all" or r[0] == name]
        times = sorted(r[1] for r in subset if not r[2])
        summary[name] = {"requests": len(subset), "errors": len(subset) - len(times),
                         "p95_ms": round(times[math.ceil(len(times) * .95) - 1], 1) if times else None}
    print(json.dumps(summary, ensure_ascii=False))
    if summary["all"]["errors"]:
        raise AssertionError("只读并发验收存在失败请求")

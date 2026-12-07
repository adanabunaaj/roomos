"""
Evaluation log: write what happens in the room to a CSV file, for the report.

One row per device per closed epoch (did it hear the chirp? what state is it in?),
plus a row when a device says hello or leaves. tools/analyze.py turns the file
into chirp loss, join times and drop times.

Turn it on with:   python -m anchor.server --log results/my_run.csv

A "label" column names the test condition (for example "1m" or "3m door closed").
Change it while the server runs, from the anchor Mac:
    curl -X POST localhost:8080/api/label -d '{"label": "3m door closed"}'
"""
import csv
import json
import time
from pathlib import Path

from aiohttp import web

COLUMNS = ["time", "label", "event", "epoch", "device", "name", "heard", "state", "pinned"]


class EvalLog:
    def __init__(self, path: str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = not self.path.exists()
        self.file = open(self.path, "a", newline="")
        self.writer = csv.writer(self.file)
        if new:
            self.writer.writerow(COLUMNS)
        self.label = ""

    def write(self, **row) -> None:
        row.setdefault("time", round(time.time(), 3))
        row.setdefault("label", self.label)
        self.writer.writerow([row.get(c, "") for c in COLUMNS])
        self.file.flush()  # so nothing is lost if the server is stopped with Ctrl+C


async def set_label(request: web.Request) -> web.Response:
    """Change the test condition written on every row. Anchor Mac only."""
    from .server import is_local
    if not is_local(request):
        raise web.HTTPForbidden(text="/api/label only works from the anchor Mac itself")
    data = json.loads(await request.text() or "{}")  # works with curl's default content type too
    log: EvalLog = request.app["evallog"]
    log.label = str(data.get("label") or "")[:60]
    print(f"[log] label is now: {log.label!r}")
    return web.json_response({"ok": True, "label": log.label})


def setup(app: web.Application, path: str) -> None:
    """Called from server.py after the roster, so the states we log are already updated."""
    log = app["evallog"] = EvalLog(path)
    beacon, detector, roster = app["beacon"], app["detector"], app["roster"]

    def on_hello(device_id, name):
        log.write(event="hello", epoch=beacon.codebook.epoch, device=device_id, name=name)

    async def on_leave(device_id):
        log.write(event="leave", epoch=beacon.codebook.epoch, device=device_id)

    async def on_epoch_closed(closed_epoch):
        heard = detector.heard.get(closed_epoch, set())
        for d in roster.devices.values():
            log.write(event="epoch", epoch=closed_epoch, device=d.device_id, name=d.name,
                      heard=int(d.device_id in heard), state=d.state, pinned=int(d.pinned))

    detector.on_hello.append(on_hello)
    detector.on_leave.insert(0, on_leave)  # before the roster forgets the device
    beacon.on_epoch_closed.append(on_epoch_closed)
    app.router.add_post("/api/label", set_label)
    print(f"[log] writing the evaluation log to {log.path}")

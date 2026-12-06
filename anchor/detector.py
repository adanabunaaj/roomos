"""
Presence Detector, anchor side: receives the codes phones heard and checks them.

Phones talk with plain HTTPS requests:
  POST /api/hello  {deviceId, name}   -> "I am here and listening"
  POST /api/proof  {deviceId, code}   -> "I heard this code"
  POST /api/status {deviceId}         -> "what is my state?"
  POST /api/leave  {deviceId}         -> "I am leaving on purpose"

Output of this module: 
app["detector"].heard[epoch] = set of device ids that proved they heard that epoch's chirp. 
Membership is built on that.
"""
import time
import secrets

from aiohttp import web

class Detector:
    def __init__(self):
        self.names: dict[str, str] = {}  # device id -> display name
        self.tokens: dict[str, str] = {} #device id -> its current session token
        self.heard: dict[int, set[str]] = {}  # epoch -> device ids with a valid proof
        self.on_hello = []  # functions to call when a device says hello 
        self.on_leave = []  # functions to call when a device leaves 

    def record(self, epoch: int, device_id: str) -> bool:
        """Remember a valid proof. Returns False if we already had it."""
        seen = self.heard.setdefault(epoch, set())
        if device_id in seen:
            return False
        seen.add(device_id)
        return True


async def read_json(request: web.Request) -> dict:
    """Read the request body and make sure it has a deviceId."""
    try:
        data = await request.json()
    except Exception:
        raise web.HTTPBadRequest(text="expected JSON")
    if not isinstance(data, dict) or not isinstance(data.get("deviceId"), str) or not data["deviceId"]:
        raise web.HTTPBadRequest(text="deviceId is required")
    data["deviceId"] = data["deviceId"][:64]
    return data


def check_token(detector: Detector, data:dict) -> None: 
    """
    The device id is publiv, the token is the secret. Both must match.
    """
    token = detector.tokens.get(data["deviceId"])
    if token is None: 
        raise web.HTTPConflict(text="say hello first")
    if not secrets.compare_digest(token, str(data.get("token") or "")):
        print(f"[token] refused {data['deviceId'][:6]}: wrong token")
        raise web.HTTPForbidden(text="wrong token")
    


def unique_name(detector: Detector, device_id: str, name: str) -> str:
    """If another device already uses this name, add a number: "Adan 2"."""
    taken = {n for d, n in detector.names.items() if d != device_id}
    base, i = name, 2
    while name in taken:
        name, i = f"{base} {i}", i + 1
    return name


def status_for(app: web.Application, device_id: str) -> dict:
    """What we tell the phone about itself - the status."""
    roster = app.get("roster")
    state = roster.state_of(device_id) if roster else None
    return {"state": state, "epoch": app["beacon"].codebook.epoch}


async def hello(request: web.Request) -> web.Response:
    """A phone introduces itself: remember its id and name."""
    data = await read_json(request)
    detector: Detector = request.app["detector"]
    #a known device must prove it is the same one and a new device gets a fresh token. 
    if data["deviceId"] in detector.tokens: 
        check_token(detector, data)
    token = detector.tokens.setdefault(data["deviceId"], secrets.token_urlsafe(16))
    name = str(data.get("name") or "")[:40] or data["deviceId"][:6]
    name = unique_name(detector, data["deviceId"], name)
    detector.names[data["deviceId"]] = name
    for callback in detector.on_hello:
        callback(data["deviceId"], name)
    print(f"[hello] {name} ({data['deviceId'][:6]})")
    return web.json_response({"ok": True, "token": token, "period": request.app["args"].period, **status_for(request.app, data["deviceId"])})


async def status(request: web.Request) -> web.Response:
    """A phone asks what its current state is."""
    data = await read_json(request)
    check_token(request.app["detector"], data)
    return web.json_response({"ok": True, **status_for(request.app, data["deviceId"])})


async def proof(request: web.Request) -> web.Response:
    """A phone sends a code it heard. This is the heart of the detector."""
    data = await read_json(request)
    app = request.app
    detector: Detector = app["detector"]
    beacon = app["beacon"]
    device_id = data["deviceId"]
    check_token(detector, data)

    # Ask the CodeBook which epoch this code belongs to, if any.
    epoch = beacon.codebook.check(str(data.get("code") or ""))

    # How long after the chirp started did the proof arrive?
    delay_ms = round((time.time() - beacon.epoch_started_at) * 1000)
    if epoch is None:
        result = "rejected"   # wrong, garbled, or too old
    elif detector.record(epoch, device_id):
        result = "valid"
    else:
        result = "duplicate"  # this device already proved this epoch

    name = detector.names[device_id]
    print(f"[proof] {result:9} epoch={epoch} from {name} (+{delay_ms} ms into the epoch)")
    # Show it in the anchor tab's log.
    await beacon.broadcast(
        {"type": "proof", "result": result, "epoch": epoch, "deviceId": device_id, "name": name, "delayMs": delay_ms}
    )
    return web.json_response({"ok": epoch is not None, "result": result, **status_for(app, device_id)})


async def leave(request: web.Request) -> web.Response:
    """A phone leaves on purpose: forget it."""
    data = await read_json(request)
    detector: Detector = request.app["detector"]
    check_token(detector, data)
    detector.tokens.pop(data["deviceId"], None)
    name = detector.names.pop(data["deviceId"], None)
    if name is not None:
        print(f"[leave] {name}")
        for callback in detector.on_leave:
            await callback(data["deviceId"])
    return web.json_response({"ok": True})


def setup(app: web.Application) -> None:
    """Called once from server.py: add the detector's addresses to the app."""
    if "beacon" not in app:
        raise RuntimeError("detector needs the beacon, enable it first")
    detector = app["detector"] = Detector()

    async def forget_old_epochs(closed_epoch: int) -> None:
        # Keep memory small: drop proof sets for epochs that closed a while ago.
        for epoch in [e for e in detector.heard if e < closed_epoch - 5]:
            del detector.heard[epoch]

    app["beacon"].on_epoch_closed.append(forget_old_epochs)
    app.router.add_post("/api/hello", hello)
    app.router.add_post("/api/status", status)
    app.router.add_post("/api/proof", proof)
    app.router.add_post("/api/leave", leave)
"""
Message Router: delivers messages inside the room.

This is the second protocol. The chirp protocol (beacon + detector + roster)
decides WHO is in the room; this module decides how members TALK.

Transport: every device keeps one WebSocket open to the anchor at /ws/room.
Fan-out: the anchor unicasts a copy to every member's socket (a star). Browsers
cannot do UDP multicast and peer relay would need WebRTC, so this is the
practical choice; the evaluation measures how it scales with the member count.

Device -> anchor (JSON text frames):
  {"type": "auth", "deviceId": "..."}                      first frame, identifies the socket
  {"type": "send", "to": "room", "seq": 7, "body": ...}    message to everyone in the room
  {"type": "send", "to": "<deviceId>", "seq": 8, "body": ...}   direct message to one device
  {"type": "ping", "t": 123.4}                             latency probe, answered immediately

Anchor -> device:
  {"type": "welcome", "deviceId", "state", "members": [...]}      reply to auth
  {"type": "message", "id", "from", "fromName", "to", "seq", "body", "ts"}
  {"type": "ack", "seq", "id", "delivered": n, "ts"}             reply to send
  {"type": "members", "members": [...], "event": {...} | null}    the member list changed
  {"type": "state", "state"}                                      this device's own state changed
  {"type": "pong", "t"}                                           reply to ping
  {"type": "error", "reason"}

Rules:
  - A device may only send and receive while it is admitted. Admitted means
    MEMBER, or SUSPECT unless the anchor runs with --strict-delivery.
  - A device that becomes EXPIRED (or leaves) gets a final "state" frame and
    its socket is closed by the anchor. Revocation is enforced here.
  - Room messages are delivered to every admitted device, including the sender,
    so everyone sees the same order (message ids increase).
  - "seq" is the sender's own counter; it is echoed in the ack so the device
    library can match acks to sends and detect losses.

Dev helper (anchor Mac only, so phones cannot use it):
  POST /api/fake {"deviceId", "name", "state": "MEMBER" | "EXPIRED"}
     puts a device straight into a state without any sound. Lets you test the
     chat with several browser tabs on the Mac.
  GET  /api/stats   counters and fan-out timings for the evaluation.
"""
from __future__ import annotations

import json
import time
import secrets

from aiohttp import WSMsgType, web

from .roster import EXPIRED, MEMBER, SUSPECT, Event, Roster


class Router:
    def __init__(self, roster, strict = False):
        self.roster = roster
        self.allowed = {MEMBER} if strict else {MEMBER, SUSPECT}
        self.sockets: dict[str, web.WebSocketResponse] = {}  # device id -> its open socket
        self.next_id = 1  
        self.stats = {"sent": 0, "delivered": 0, "rejected": 0, "send_failures": 0, "fanout_ms": []}

    # helpers
    def admitted(self, device_id: str):
        return self.roster.state_of(device_id) in self.allowed

    def recipients(self):
        """Admitted devices that currently have a socket open."""
        return [d for d in self.sockets if self.admitted(d)]

    def member_list(self):
        """What devices get to see about each other: admitted devices only."""
        return [
            {"deviceId": d.device_id, "name": d.name, "state": d.state}
            for d in self.roster.devices.values()
            if d.state in self.allowed
        ]

    async def send_to(self, device_id, frame):
        ws = self.sockets.get(device_id)
        if ws is None or ws.closed:
            return False
        try:
            await ws.send_str(json.dumps(frame))
            return True
        except (ConnectionError, RuntimeError):
            self.stats["send_failures"] += 1
            return False

    async def fan_out(self, targets, frame):
        t0 = time.perf_counter()
        delivered = 0
        for d in targets:
            if await self.send_to(d, frame):
                delivered += 1
        self.stats["fanout_ms"].append(round((time.perf_counter() - t0) * 1000, 3))
        if len(self.stats["fanout_ms"]) > 5000:
            del self.stats["fanout_ms"][:-5000]
        self.stats["delivered"] += delivered
        return delivered

    #what the roster tells us

    async def on_roster_events(self, events) -> None:
        """Called after every roster change: tell devices, and cut off the dropped ones."""
        for e in events:
            if e.kind in ("joined", "recovered", "suspect", "dropped"):
                await self.send_to(e.device_id, {"type": "state", "state": self.roster.state_of(e.device_id)})
            if e.kind in ("dropped", "left") or (e.kind == "suspect" and SUSPECT not in self.allowed):
                await self.kick(e.device_id, e.kind)

        visible = [e for e in events if e.kind in ("joined", "dropped", "left")]
        for e in visible or [None]:
            frame = {"type": "members", "members": self.member_list(), "event": e.to_json() if e else None}
            await self.fan_out(self.recipients(), frame)

    async def kick(self, device_id: str, why: str) -> None:
        ws = self.sockets.pop(device_id, None)
        if ws is not None and not ws.closed:
            try:
                await ws.close(code=4001, message=why.encode())
            except Exception:
                pass

    #one device's socket

    async def handle(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        device_id: str | None = None
        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    if msg.type == WSMsgType.ERROR:
                        break
                    continue
                try:
                    frame = json.loads(msg.data)
                except ValueError:
                    await ws.send_str(json.dumps({"type": "error", "reason": "not JSON"}))
                    continue
                kind = frame.get("type")

                if kind == "auth":
                    device_id = str(frame.get("deviceId") or "")[:64]
                    if self.roster.state_of(device_id) is None:
                        await ws.send_str(json.dumps({"type": "error", "reason": "unknown device, say hello first"}))
                        await ws.close(code=4000)
                        return ws
                    token = request.app["detector"].tokens.get(device_id)
                    if token is None or not secrets.compare_digest(token, str(frame.get("token") or "")):
                        await ws.send_str(json.dumps({"type": "error", "reason": "wrong token"}))
                        await ws.close(code=4003)
                        return ws
                    old = self.sockets.get(device_id)
                    if old is not None and old is not ws and not old.closed:
                        await old.close(code=4002, message=b"replaced")  
                    self.sockets[device_id] = ws
                    await ws.send_str(json.dumps({
                        "type": "welcome", "deviceId": device_id,
                        "state": self.roster.state_of(device_id), "members": self.member_list(),
                    }))
                    print(f"[router] socket open  {self.roster.devices[device_id].name} ({device_id[:6]})")

                elif device_id is None:
                    await ws.send_str(json.dumps({"type": "error", "reason": "auth first"}))

                elif kind == "ping":
                    await ws.send_str(json.dumps({"type": "pong", "t": frame.get("t"), "ts": time.time() * 1000}))

                elif kind == "send":
                    await self.route(device_id, frame, ws)

                else:
                    await ws.send_str(json.dumps({"type": "error", "reason": f"unknown type {kind!r}"}))
        finally:
            if device_id is not None and self.sockets.get(device_id) is ws:
                del self.sockets[device_id]
                print(f"[router] socket closed {device_id[:6]}")
        return ws

    async def route(self, sender: str, frame: dict, ws: web.WebSocketResponse) -> None:
        """Deliver one message and ack the sender."""
        seq = frame.get("seq")
        if not self.admitted(sender):
            self.stats["rejected"] += 1
            await ws.send_str(json.dumps({"type": "error", "reason": "not in the room", "seq": seq,
                                          "state": self.roster.state_of(sender)}))
            return
        to = str(frame.get("to") or "room")
        if to == "room":
            targets = self.recipients()
        elif self.admitted(to):
            targets = [to] + ([sender] if sender != to else [])  # for the sender to see its own DM too
        else:
            self.stats["rejected"] += 1
            await ws.send_str(json.dumps({"type": "error", "reason": "recipient not in the room", "seq": seq}))
            return

        msg_id = self.next_id
        self.next_id += 1
        out = {
            "type": "message", "id": msg_id, "from": sender, "fromName": self.roster.devices[sender].name,
            "to": to, "seq": seq, "body": frame.get("body"), "ts": round(time.time() * 1000),
        }
        self.stats["sent"] += 1
        delivered = await self.fan_out(targets, out)
        await ws.send_str(json.dumps({"type": "ack", "seq": seq, "id": msg_id, "delivered": delivered, "ts": out["ts"]}))


#dev endpoints

async def fake(request: web.Request) -> web.Response:
    """Put a device straight into a state, no sound needed. Anchor Mac only."""
    from .server import is_local
    if not is_local(request):
        raise web.HTTPForbidden(text="/api/fake only works from the anchor Mac itself")
    data = await request.json()
    device_id = str(data.get("deviceId") or "")[:64]
    if not device_id:
        raise web.HTTPBadRequest(text="deviceId is required")
    app = request.app
    roster: Roster = app["roster"]
    detector = app["detector"]
    epoch = app["beacon"].codebook.epoch
    name = str(data.get("name") or "")[:40] or device_id[:6]
    from .detector import unique_name
    detector.names.setdefault(device_id, unique_name(detector, device_id, name))
    token = detector.tokens.setdefault(device_id, secrets.token_urlsafe(16))
    roster.add(device_id, detector.names[device_id], epoch=epoch)
    state = data.get("state", MEMBER)
    if state not in (MEMBER, EXPIRED):
        raise web.HTTPBadRequest(text="state must be MEMBER or EXPIRED")
    events = roster.force(device_id, state, epoch)
    await app["roster_push"](events) 
    return web.json_response({"ok": True, "token": token, "state": roster.state_of(device_id)})


async def stats(request: web.Request) -> web.Response:
    router: Router = request.app["router"]
    fan = router.stats["fanout_ms"]
    return web.json_response({
        **{k: v for k, v in router.stats.items() if k != "fanout_ms"},
        "open_sockets": len(router.sockets),
        "members": len(router.member_list()),
        "fanout_ms_mean": round(sum(fan) / len(fan), 3) if fan else None,
        "fanout_ms_max": max(fan) if fan else None,
        "fanout_samples": len(fan),
    })


def setup(app: web.Application) -> None:
    """Called once from server.py, after roster.setup:

        from . import router
        router.setup(app)
    """
    if "roster" not in app:
        raise RuntimeError("router needs the roster, enable it first")
    args = app["args"]
    router = app["router"] = Router(app["roster"], strict=getattr(args, "strict_delivery", False))
    app.setdefault("on_roster_events", []).append(router.on_roster_events)
    app.router.add_get("/ws/room", router.handle)
    app.router.add_post("/api/fake", fake)
    app.router.add_get("/api/stats", stats)
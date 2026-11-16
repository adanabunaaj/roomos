"""
Presence Beacon: 
starts a new epoch every T seconds and tells the anchor tab to chirp.
The Python side picks the code and keeps time. 
The sound itself is played by the anchor tab (web/anchor.html), which is connected to us by a WebSocket.
"""
import asyncio
import json
import time

from aiohttp import WSMsgType, web

from .codes import CodeBook

class Beacon:
    def __init__(self, room_id: str, period: float, window: int):
        self.period = period  # T: seconds between chirps
        self.codebook = CodeBook(room_id, window)
        self.epoch_started_at = 0.0  # clock time when the current epoch began
        self.tabs: set[web.WebSocketResponse] = set()  # connected anchor tabs
        self.on_epoch_closed = []  # functions to call when an epoch closes (step 5)

    async def broadcast(self, message: dict):
        """Send a message to every connected anchor tab."""
        text = json.dumps(message)
        for ws in list(self.tabs):
            try:
                await ws.send_str(text)
            except (ConnectionError, RuntimeError):
                self.tabs.discard(ws)

    async def tick(self):
        """Start one new epoch."""
        epoch, payload, closed = self.codebook.next_epoch()
        self.epoch_started_at = time.time()

        # Tell the anchor tab to play this code as a chirp.
        await self.broadcast({"type": "chirp", "epoch": epoch, "payload": payload})
        if closed is not None:
            for callback in self.on_epoch_closed:
                await callback(closed)

    async def run(self) -> None:
        """Tick forever, once every period."""
        next_tick = time.monotonic()
        while True:
            await self.tick()
            next_tick += self.period
            await asyncio.sleep(max(0.0, next_tick - time.monotonic()))


async def anchor_ws(request: web.Request) -> web.WebSocketResponse:
    """The WebSocket the anchor tab connects to."""
    from .server import is_local

    # Only the Mac itself may be the anchor tab, so a phone cannot read the codes this way.
    if not is_local(request):
        raise web.HTTPForbidden(text="The anchor tab must be opened on the anchor Mac itself.")
    beacon: Beacon = request.app["beacon"]
    args = request.app["args"]
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)

    # First message is the settings o the tab can display them.
    await ws.send_str(
        json.dumps(
            {
                "type": "config",
                "room": args.room,
                "period": args.period,
                "window": args.window,
                "joinAfter": args.join_after,
                "dropAfter": args.drop_after,
            }
        )
    )
    beacon.tabs.add(ws)
    try:
        # Keep the connection open until the tab closes it.
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        beacon.tabs.discard(ws)
    return ws


def setup(app: web.Application) -> None:
    """Called once from server.py: add the beacon to the app and start its clock."""
    args = app["args"]
    beacon = app["beacon"] = Beacon(args.room, args.period, args.window)
    app.router.add_get("/ws/anchor", anchor_ws)

    async def start(app):
        app["beacon_task"] = asyncio.create_task(beacon.run())

    async def stop(app):
        app["beacon_task"].cancel()

    app.on_startup.append(start)
    app.on_cleanup.append(stop)
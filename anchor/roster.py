from __future__ import annotations

import asyncio
from dataclasses import dataclass, field


PENDING, MEMBER, SUSPECT, EXPIRED = "PENDING", "MEMBER", "SUSPECT", "EXPIRED"
FORGET_AFTER = 20  # missed chirps in a row before a device that is not in the room is forgotten

@dataclass
class Device: 
    device_id: str
    name: str
    state: str = PENDING
    hits: int = 0 #count of heard chirps back to abck
    misses: int = 0 #count of missed chirps back to back
    since_epoch: int = 0 #epoch of hello 
    pinned: bool = False
    joined_epoch: int | None = None #most recent MEMBER time
    dropped_epoch: int | None = None #most recent EXPIRED time

@dataclass 
class Event: 
    epoch: int 
    kind: str #joined, suspect, recovered, dropped, left
    device_id: str
    name: str
    reason: str = ""

    def to_json(self): 
        return {
                "epoch": self.epoch, 
                "kind": self.kind, 
                "deviceId": self.device_id, 
                "name": self.name, 
                "reason": self.reason
                }

class Roster: 
    def __init__(self, join_after = 2, drop_after = 3, suspect_after = 1): 
        if join_after < 1 or drop_after < 1 or suspect_after < 1: 
            raise ValueError("join_after, drop_after and suspect_after must be >= 1")
        if suspect_after > drop_after: 
            raise ValueError("suspect_after cannot be larger than drop_after")

        self.join_after = join_after 
        self.drop_after = drop_after
        self.suspect_after = suspect_after
        self.devices: dict[str, Device] = {}
        self.events: list[Event] = []

    #calls to read state
    def state_of(self, device_id): 
        #returns string or none
        d = self.devices.get(device_id)
        return d.state if d else None

    def snapshot(self): 
        return [
            {"deviceId": d.device_id, "name": d.name, "state": d.state, "hits": d.hits, "misses": d.misses}
            for d in self.devices.values()
        ]

    def members(self, include_suspect = True): 
        if include_suspect: 
            allowed = {MEMBER, SUSPECT}
        else: 
            allowed = {MEMBER}

        return [d.device_id for d in self.devices.values() if d.state in allowed]

    #calls to modify state
    def add(self, device_id, name, epoch=0): 
        d = self.devices.get(device_id)
        if d is None: 
            #create new
            d = self.devices[device_id] = Device(device_id, name, since_epoch=epoch)
        else: 
            #just rename
            d.name = name 
        return d

    def remove(self, device_id, epoch=0): 
        d = self.devices.pop(device_id, None)
        if d is None: 
            return None 

        return self._emit(Event(epoch, "left", d.device_id, d.name, "aked to leave"))

    def close_epoch(self, epoch, heard): 
        """
        Epoch `epoch` is over and its code is no longer accepted. `heard` is the set
        of device ids with a valid proof for it. Update every device and return the events.
        """

        events = []
        for d in self.devices.values(): 
            if d.device_id in heard: 
                events += self._hit(d, epoch)
            elif d.pinned or epoch <= d.since_epoch: 
                continue
            else: 
                events += self._miss(d, epoch)

        return events

    def force(self, device_id: str, state: str, epoch: int = 0, pin: bool = True) -> list[Event]:
    
        d = self.devices[device_id]
        d.hits = d.misses = 0
        if state == MEMBER:
            d.pinned = pin
            if d.state == MEMBER:
                return []
            d.state, d.joined_epoch = MEMBER, epoch
            return [self._emit(Event(epoch, "joined", d.device_id, d.name, "registered by hand"))]
        if state == EXPIRED:
            d.pinned = False
            if d.state == EXPIRED:
                return []
            d.state, d.dropped_epoch = EXPIRED, epoch
            return [self._emit(Event(epoch, "dropped", d.device_id, d.name, "removed by hand"))]
        raise ValueError("force() only supports MEMBER or EXPIRED")

    #state machine updates
    def _hit(self, d, epoch): 
            d.hits += 1
            d.misses = 0
    
            if d.state in (PENDING, EXPIRED) and d.hits >= self.join_after: 
                d.state = MEMBER
                d.joined_epoch = epoch
                return [self._emit(Event(epoch, "joined", d.device_id, d.name, f"heard {d.hits} chirps in a row"))]
    
            if d.state == SUSPECT: 
                d.state = MEMBER
                return [self._emit(Event(epoch, "recovered", d.device_id, d.name, "heard a chirp again"))]
    
            return []
    
    def _miss(self, d, epoch): 
        d.misses += 1
        d.hits = 0
        
        events = []
        if d.state == MEMBER and d.misses >= self.suspect_after:
            d.state = SUSPECT
            events.append(self._emit(Event(epoch, "suspect", d.device_id, d.name, f"missed {d.misses} chirp(s)")))
        
        if d.state == SUSPECT and d.misses >= self.drop_after:
            d.state = EXPIRED
            d.dropped_epoch = epoch
            events.append(self._emit(Event(epoch, "dropped", d.device_id, d.name, f"missed {d.misses} chirps in a row")))
        return events

    def _emit(self, e): 
        self.events.append(e)
        return e

#live server 
def setup(app): 
    """
        Called once from server.py, after beacon.setup and detector.setup:

        from . import roster
        roster.setup(app)
    """

    if "beacon" not in app or "detector" not in app: 
        raise RuntimeError("roster needs the beacon and the detector, enable them first")
    args = app["args"]
    beacon = app["beacon"]
    detector = app["detector"]
    roster = app["roster"] = Roster(join_after=args.join_after, drop_after=args.drop_after,
                                suspect_after=getattr(args, "suspect_after", 1))

    async def push(events): 
        for e in events:
            print(f"[roster] {e.kind:9} {e.name} ({e.device_id[:6]}) {e.reason}")
        await beacon.broadcast({"type": "roster", "devices": roster.snapshot(), "events": [e.to_json() for e in events]})
        if events:
            for callback in app.get("on_roster_events", []):
                await callback(events)

    def on_hello(device_id, name): 
        roster.add(device_id, name, epoch=beacon.codebook.epoch)
        asyncio.get_running_loop().create_task(push([]))

    async def on_leave(device_id):
        e = roster.remove(device_id, epoch=beacon.codebook.epoch)
        await push([e] if e else [])

    async def on_epoch_closed(closed_epoch):
        heard = detector.heard.get(closed_epoch, set())
        events = roster.close_epoch(closed_epoch, heard)
        await push(events)

        # Forget devices that are not in the room and have been missing for a while.
        stale = [d.device_id for d in roster.devices.values()
                 if not d.pinned and d.state in (PENDING, EXPIRED) and d.misses >= FORGET_AFTER]
        for device_id in stale:
            print(f"[roster] forgot  {roster.devices.pop(device_id).name} ({device_id[:6]})")
            detector.names.pop(device_id, None)
            detector.tokens.pop(device_id, None)
        if stale:
            await push([])

    app["roster_push"] = push
    detector.on_hello.append(on_hello)
    detector.on_leave.append(on_leave)
    beacon.on_epoch_closed.append(on_epoch_closed)
"""
RoomOS simulator: N virtual clients, fake epochs, the real membership rules.

No sound, no network, no real time. Each epoch we decide which clients "heard"
the chirp (by rolling a die per client) and hand that set to the same Roster the
live anchor uses. Thousands of epochs run in well under a second, so we can
sweep T, M, K and loss rates and measure:

  join latency        epochs from walking in until the roster says MEMBER
  revocation latency  epochs from walking out until the roster says EXPIRED
  false drops         a client dropped while it was actually in the room
  false presence      epochs an outside client was still counted as a member

"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from anchor.roster import EXPIRED, MEMBER, PENDING, SUSPECT, Roster

Schedule = list[tuple[int, str]]  


@dataclass
class Client:
    device_id: str
    p_hear: float = 0.95
    p_hear_outside: float = 0.0
    schedule: Schedule = field(default_factory=list)
    hello_epoch: int = 0

    def starts_inside(self):
        return not self.schedule or self.schedule[0][1] == "out"

    def inside(self, epoch):
        state = self.starts_inside()
        for at, what in self.schedule:  #replay the schedule up to this epoch
            if at > epoch:
                break
            state = what == "in"
        return state

    def entries(self):
        """Epochs at which the client walked in (epoch 1 counts if it starts inside)."""
        eps = [at for at, what in self.schedule if what == "in"]
        if self.starts_inside():
            eps = [1] + eps
        return eps

    def exits(self):
        return [at for at, what in self.schedule if what == "out"]


class Simulation:
    def __init__(self, join_after: int = 2, drop_after: int = 3, suspect_after: int = 1, seed = None):
        self.roster = Roster(join_after=join_after, drop_after=drop_after, suspect_after=suspect_after)
        self.clients: list[Client] = []
        self.rng = random.Random(seed)
        self.epochs_run = 0
        self.trace: dict[int, dict[str, tuple[bool, bool, str | None]]] = {}

    def add(self, client):
        self.clients.append(client)
        return client

    #running
    def step(self, epoch):
        """One epoch: the anchor chirps, each client may hear it, the roster closes the epoch."""
        heard: set[str] = set()
        for c in self.clients:
            if c.hello_epoch == epoch or (epoch == 1 and c.hello_epoch <= 1):
                # The device opened the page
                self.roster.add(c.device_id, c.device_id, epoch=c.hello_epoch)
            if self.roster.state_of(c.device_id) is None:
                continue  # not on the page yet
            p = c.p_hear if c.inside(epoch) else c.p_hear_outside
            if self.rng.random() < p:
                heard.add(c.device_id)
        self.roster.close_epoch(epoch, heard)
        self.trace[epoch] = {
            c.device_id: (c.inside(epoch), c.device_id in heard, self.roster.state_of(c.device_id)) for c in self.clients
        }
        self.epochs_run = epoch
        return heard

    def run(self, epochs):
        for e in range(1, epochs + 1):
            self.step(e)
        return self

    #metrics

    def metrics(self, period = 1.0, include_suspect = True):
        """Summarise the run. `period` is T in seconds, so latencies come out in seconds.
        `include_suspect` says whether a SUSPECT client counts as present (same knob as
        Roster.members()).

        Latency convention: a client that walks in at epoch e and is admitted when epoch
        e+M-1 closes has waited M periods (the close happens one period after the chirp).
        So latency_epochs = event.epoch - entry_epoch + 1.
        """
        present_states = {MEMBER, SUSPECT} if include_suspect else {MEMBER}
        events = self.roster.events
        join_lat, revoke_lat = [], []
        false_drops = 0
        false_joins = 0
        inside_epochs = 0          # client-epochs spent inside
        outside_epochs = 0
        missing_epochs = 0         # inside but not counted present
        false_present_epochs = 0   # outside but still counted present
        never_joined = 0
        never_revoked = 0

        for c in self.clients:
            mine = [e for e in events if e.device_id == c.device_id]
            for entry in c.entries():
                hit = next((e for e in mine if e.kind == "joined" and e.epoch >= entry), None)
                if hit is None:
                    never_joined += 1
                else:
                    join_lat.append((hit.epoch - entry + 1) * period)
            for exit_ in c.exits():
                hit = next((e for e in mine if e.kind == "dropped" and e.epoch >= exit_), None)
                if hit is None:
                    never_revoked += 1
                else:
                    revoke_lat.append((hit.epoch - exit_ + 1) * period)
            for e in mine:
                if e.kind == "dropped" and c.inside(e.epoch):
                    false_drops += 1
                if e.kind == "joined" and not c.inside(e.epoch):
                    false_joins += 1

        for epoch, row in self.trace.items():
            for device_id, (inside, _heard, state) in row.items():
                present = state in present_states
                if inside:
                    inside_epochs += 1
                    if not present:
                        missing_epochs += 1
                else:
                    outside_epochs += 1
                    if present:
                        false_present_epochs += 1

        hours_inside = inside_epochs * period / 3600 if inside_epochs else 0
        return {
            "epochs": self.epochs_run,
            "clients": len(self.clients),
            "join_latency_mean_s": _mean(join_lat),
            "join_latency_max_s": max(join_lat) if join_lat else None,
            "revocation_latency_mean_s": _mean(revoke_lat),
            "revocation_latency_p95_s": _pct(revoke_lat, 0.95),
            "revocation_latency_max_s": max(revoke_lat) if revoke_lat else None,
            "false_drops": false_drops,
            "false_drops_per_client_hour": (false_drops / hours_inside) if hours_inside else None,
            "false_joins": false_joins,
            "availability": 1 - missing_epochs / inside_epochs if inside_epochs else None,
            "false_presence": false_present_epochs / outside_epochs if outside_epochs else None,
            "never_joined": never_joined,
            "never_revoked": never_revoked,
        }


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(q * (len(s) - 1))))]


def fmt_state(state: str | None) -> str:
    """One character per state for the trace printout."""
    return {PENDING: ".", MEMBER: "M", SUSPECT: "s", EXPIRED: "x", None: " "}[state]
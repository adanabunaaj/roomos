"""
Run one simulated room and watch membership evolve.

    python -m sim.run                         # 6 clients, defaults
    python -m sim.run --clients 10 --loss 0.2 --join-after 2 --drop-after 3
    python -m sim.run --out-at 30 --back-at 60 --epochs 90 --trace

"""
from __future__ import annotations

import argparse
import json

from .model import Client, Simulation, fmt_state


def build(args: argparse.Namespace) -> Simulation:
    sim = Simulation(join_after=args.join_after, drop_after=args.drop_after,
                     suspect_after=args.suspect_after, seed=args.seed)
    for i in range(args.clients):
        # Half the clients stay the whole time; the other half walk out at --out-at
        # and (optionally) come back at --back-at.
        schedule = []
        if args.out_at and i % 2 == 1:
            schedule.append((args.out_at, "out"))
            if args.back_at:
                schedule.append((args.back_at, "in"))
        sim.add(Client(f"c{i}", p_hear=1 - args.loss, p_hear_outside=args.leak, schedule=schedule))
    return sim


def print_trace(sim: Simulation) -> None:
    ids = [c.device_id for c in sim.clients]
    print("epoch  " + " ".join(f"{i:>3}" for i in ids))
    for epoch in sorted(sim.trace):
        row = sim.trace[epoch]
        cells = []
        for i in ids:
            inside, heard, state = row[i]
            cells.append(f"{'*' if heard else ' '}{fmt_state(state)}{'I' if inside else 'o'}")
        line = f"{epoch:>5}  " + " ".join(cells)
        kinds = [e for e in sim.roster.events if e.epoch == epoch]
        if kinds:
            line += "   " + ", ".join(f"{e.kind} {e.device_id}" for e in kinds)
        print(line)


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="RoomOS membership simulator")
    p.add_argument("--clients", type=int, default=6)
    p.add_argument("--epochs", type=int, default=60)
    p.add_argument("--period", type=float, default=5.0, help="T in seconds, only used to report latencies")
    p.add_argument("--join-after", type=int, default=2, help="M")
    p.add_argument("--drop-after", type=int, default=3, help="K")
    p.add_argument("--suspect-after", type=int, default=1, help="S")
    p.add_argument("--loss", type=float, default=0.1, help="chance a client inside misses a chirp")
    p.add_argument("--leak", type=float, default=0.0, help="chance a client outside still hears a chirp")
    p.add_argument("--out-at", type=int, default=30, help="epoch at which every other client walks out (0 = nobody)")
    p.add_argument("--back-at", type=int, default=0, help="epoch at which they walk back in (0 = never)")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--trace", action="store_true", help="print the epoch-by-epoch table")
    args = p.parse_args(argv)

    sim = build(args).run(args.epochs)
    if args.trace:
        print_trace(sim)
        print()
    print(json.dumps(sim.metrics(period=args.period), indent=2))


if __name__ == "__main__":
    main()
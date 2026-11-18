"""
Parameter sweep: how do T, M, K and the chirp loss rate trade off?

    python -m sim.sweep                 # writes results/sweep.csv and two PNGs
    python -m sim.sweep --runs 50       # more seeds per point (smoother curves)

Scenario per (T, M, K, loss) point, repeated over several seeds:
  - N clients open the page at epoch 1 and stay inside for the whole run
    (these measure join latency, false drops and availability)
  - N more clients stay inside until the middle of the run, then walk out
    (these measure revocation latency and false presence)

Outputs:
  results/sweep.csv         one row per parameter point (means over the seeds)
  results/tradeoff.png      revocation latency vs. false drops/hour, one curve per loss rate, K labelled
  results/join_latency.png  join latency vs. T for each M
"""
from __future__ import annotations

import argparse
import csv
import itertools
from pathlib import Path

from .model import Client, Simulation

FIELDS = [
    "period", "join_after", "drop_after", "loss", "runs",
    "join_latency_mean_s", "revocation_latency_mean_s", "revocation_latency_p95_s",
    "false_drops_per_client_hour", "availability", "false_presence", "never_revoked",
]


def one_point(period: float, M: int, K: int, loss: float, clients: int, epochs: int, runs: int) -> dict:
    acc: dict[str, list[float]] = {f: [] for f in FIELDS}
    for seed in range(runs):
        sim = Simulation(join_after=M, drop_after=K, seed=seed)
        for i in range(clients):
            sim.add(Client(f"stay{i}", p_hear=1 - loss))
            sim.add(Client(f"leave{i}", p_hear=1 - loss, schedule=[(epochs // 2, "out")]))
        m = sim.run(epochs).metrics(period=period)
        for f in FIELDS:
            if f in m and m[f] is not None:
                acc[f].append(m[f])
    row = {"period": period, "join_after": M, "drop_after": K, "loss": loss, "runs": runs}
    for f in FIELDS[5:]:
        row[f] = sum(acc[f]) / len(acc[f]) if acc[f] else None
    return row


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description="RoomOS parameter sweep")
    p.add_argument("--periods", default="2,3,5,8", help="T values in seconds")
    p.add_argument("--join-after", default="1,2,3", help="M values")
    p.add_argument("--drop-after", default="1,2,3,4,5", help="K values")
    p.add_argument("--loss", default="0.02,0.1,0.3", help="per-chirp miss probabilities")
    p.add_argument("--clients", type=int, default=10, help="clients per group (stayers and leavers)")
    p.add_argument("--epochs", type=int, default=400)
    p.add_argument("--runs", type=int, default=20, help="seeds per point")
    p.add_argument("--out", default="results")
    args = p.parse_args(argv)

    grid = itertools.product(
        [float(x) for x in args.periods.split(",")],
        [int(x) for x in args.join_after.split(",")],
        [int(x) for x in args.drop_after.split(",")],
        [float(x) for x in args.loss.split(",")],
    )
    rows = [one_point(T, M, K, loss, args.clients, args.epochs, args.runs) for T, M, K, loss in grid]

    out = Path(args.out)
    out.mkdir(exist_ok=True)
    with open(out / "sweep.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {out / 'sweep.csv'} ({len(rows)} points)")
    plot(rows, out)


def plot(rows: list[dict], out: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed, skipping the figures (pip install matplotlib)")
        return

    # Figure 1: the tradeoff. Fix T=5, M=2; one curve per loss rate; points are K.
    T0, M0 = 5.0, 2
    sub = [r for r in rows if r["period"] == T0 and r["join_after"] == M0]
    if not sub:
        sub = [r for r in rows if r["period"] == rows[0]["period"] and r["join_after"] == rows[0]["join_after"]]
        T0, M0 = sub[0]["period"], sub[0]["join_after"]
    fig, ax = plt.subplots(figsize=(6, 4.2))
    for loss in sorted({r["loss"] for r in sub}):
        pts = sorted([r for r in sub if r["loss"] == loss], key=lambda r: r["drop_after"])
        xs = [r["false_drops_per_client_hour"] or 0 for r in pts]
        ys = [r["revocation_latency_mean_s"] or 0 for r in pts]
        ax.plot(xs, ys, "o-", label=f"loss {loss:.0%}")
        for r, x, y in zip(pts, xs, ys):
            ax.annotate(f"K={r['drop_after']}", (x, y), textcoords="offset points", xytext=(4, 4), fontsize=8)
    ax.set_xlabel("false drops per client-hour (kicked while inside)")
    ax.set_ylabel("revocation latency, mean (s)")
    ax.set_title(f"Drop threshold K: revocation speed vs. false kicks (T={T0:g}s, M={M0})")
    ax.set_xscale("symlog", linthresh=0.1)
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / "tradeoff.png", dpi=150)
    print(f"wrote {out / 'tradeoff.png'}")

    # Figure 2: join latency vs T for each M (loss fixed to the smallest in the sweep, K to 3 if present).
    loss0 = min(r["loss"] for r in rows)
    Ks = sorted({r["drop_after"] for r in rows})
    K0 = 3 if 3 in Ks else Ks[0]
    fig, ax = plt.subplots(figsize=(6, 4.2))
    for M in sorted({r["join_after"] for r in rows}):
        pts = sorted([r for r in rows if r["join_after"] == M and r["loss"] == loss0 and r["drop_after"] == K0], key=lambda r: r["period"])
        ax.plot([r["period"] for r in pts], [r["join_latency_mean_s"] for r in pts], "o-", label=f"M={M}")
    ax.set_xlabel("chirp period T (s)")
    ax.set_ylabel("join latency, mean (s)")
    ax.set_title(f"Join threshold M: time to be admitted (loss {loss0:.0%}, K={K0})")
    ax.grid(True, alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out / "join_latency.png", dpi=150)
    print(f"wrote {out / 'join_latency.png'}")


if __name__ == "__main__":
    main()
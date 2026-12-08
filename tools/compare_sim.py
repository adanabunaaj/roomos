"""
Check the simulator against the real room test, then use it to answer what we cannot measure by hand.

Input: the summary file analyze.py writes (one row per position with the measured loss).
For every INSIDE position it runs the simulator at that measured loss and compares:
  - time to join            (real vs simulator)
  - time to kick a leaver   (real vs simulator)
  - mistaken kicks per hour (simulator only: too rare to see in a short test)
For every OUTSIDE position it works out how often a phone there would get in by
hearing M leaked chirps in a row.

Usage:
  python tools/compare_sim.py results/room_test_summary.csv --plot

It also checks, at the measured loss, that join and kick times stay the same
however many phones are in the room (2 to 200), and saves *_members.png.
"""
import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so "sim" can be imported
from sim.model import Client, Simulation  # noqa: E402


def simulate(loss, T, M, K, runs=30, clients=10, epochs=400):
    join, kick, false_hr = [], [], []
    for seed in range(runs):
        sim = Simulation(join_after=M, drop_after=K, seed=seed)
        for i in range(clients):
            sim.add(Client(f"stay{i}", p_hear=1 - loss))
            sim.add(Client(f"leave{i}", p_hear=1 - loss, schedule=[(epochs // 2, "out")]))
        m = sim.run(epochs).metrics(period=T)
        for out, key in ((join, "join_latency_mean_s"), (kick, "revocation_latency_mean_s"),
                         (false_hr, "false_drops_per_client_hour")):
            if m.get(key) is not None:
                out.append(m[key])
    mean = lambda xs: sum(xs) / len(xs) if xs else None
    return mean(join), mean(kick), mean(false_hr)


def by_members(loss, T, M, K, sizes=(2, 10, 50, 100, 200), runs=30):
    """Join and kick times for rooms of different sizes, same loss. They should stay flat."""
    out = []
    for n in sizes:
        out.append((n, *simulate(loss, T, M, K, runs=runs, clients=max(1, n // 2))))
    return out


def outsider_minutes(heard, T, M):
    """Expected minutes until a phone outside hears M chirps in a row (and gets in)."""
    if heard <= 0:
        return float("inf")
    if heard >= 1:
        return M * T / 60
    epochs = (1 - heard ** M) / ((1 - heard) * heard ** M)
    return epochs * T / 60


def fmt(x, unit=""):
    return "-" if x in (None, "") else f"{float(x):.1f}{unit}"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("summary", help="the *_summary.csv file from analyze.py")
    p.add_argument("--period", type=float, default=5.0, help="T used in the test")
    p.add_argument("--join-after", type=int, default=2, help="M used in the test")
    p.add_argument("--drop-after", type=int, default=3, help="K used in the test")
    p.add_argument("--plot", action="store_true")
    a = p.parse_args()
    T, M, K = a.period, a.join_after, a.drop_after
    rows = list(csv.DictReader(open(a.summary)))

    inside = []
    print(f"\nInside the room (T={T:g} s, M={M}, K={K})")
    print(f"{'position':22} {'loss':>6} | {'join real':>9} {'join sim':>9} | {'kicked by mistake (test)':>24} {'mistakes/hr (sim)':>17}")
    for r in rows:
        if r["where"] != "inside" or not r["loss"]:
            continue
        loss = float(r["loss"])
        sj, sk, sf = simulate(loss, T, M, K)
        inside.append((r, sj, sk, sf))
        print(f"{r['label']:22} {loss:6.0%} | {fmt(r['join_mean_s'], ' s'):>9} {fmt(sj, ' s'):>9} | "
              f"{r['drops'] or 0:>24} {fmt(sf):>17}")

    # Kicks while walking out are logged under the outside labels (the label is set before walking out).
    walkouts = [float(r["drop_mean_s"]) for r in rows if r["where"] == "outside" and r["drop_mean_s"]
                for _ in range(int(r["drops"]))]
    real_kick = sum(walkouts) / len(walkouts) if walkouts else None
    ref = min(inside, key=lambda t: abs(float(t[0]["loss"]) - 0.1)) if inside else None
    sim_kick = ref[2] if ref else None
    print(f"\nTime to kick someone who walked out: real {fmt(real_kick, ' s')} "
          f"({len(walkouts)} walk-outs), simulator {fmt(sim_kick, ' s')}")

    if ref:
        ref_loss = float(ref[0]["loss"])
        sizes = by_members(ref_loss, T, M, K)
        print(f"\nDoes the number of phones matter? (simulator, {ref_loss:.0%} loss, the {ref[0]['label']} result)")
        print(f"{'phones':>6} {'join':>8} {'kick':>8} {'mistakes/hr':>12}")
        for n, j, k, f in sizes:
            print(f"{n:6} {fmt(j, ' s'):>8} {fmt(k, ' s'):>8} {fmt(f):>12}")

    print(f"\nOutside the room (M={M}: a phone outside needs {M} leaked chirps in a row to get in)")
    for r in rows:
        if r["where"] != "outside" or not r["loss"]:
            continue
        heard = 1 - float(r["loss"])
        mins = outsider_minutes(heard, T, M)
        when = ("never (heard nothing)" if mins == float("inf")
                else f"about once every {mins:.1f} min" if mins < 10 else f"about once every {mins:.0f} min")
        print(f"{r['label']:22} heard {heard:5.0%} of chirps -> would get in {when}")

    if a.plot and inside:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from plotstyle import REAL, SIM, plt, title
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9, 3.6), gridspec_kw={"width_ratios": [len(inside), 1.2]})
        w = 0.36
        x = list(range(len(inside)))
        real = [float(r["join_mean_s"]) if r["join_mean_s"] else 0 for r, *_ in inside]
        sim = [sj or 0 for _, sj, _, _ in inside]
        ax1.bar([i - w / 2 for i in x], real, w, color=REAL, label="real phone")
        ax1.bar([i + w / 2 for i in x], sim, w, color=SIM, label="simulator")
        ax1.set_xticks(x, [f"{r['label']}\n({float(r['loss']):.0%} loss)" for r, *_ in inside])
        ax1.set_ylabel("seconds")
        ax1.legend(loc="upper left")
        title(ax1, "Time to join", "measured vs simulated at the same loss")
        ax2.bar([0 - w / 2], [real_kick or 0], w, color=REAL)
        ax2.bar([0 + w / 2], [sim_kick or 0], w, color=SIM)
        ax2.set_xticks([0], [f"walk out\n({len(walkouts)} tries)"])
        ax2.set_xlim(-0.8, 0.8)
        title(ax2, "Time to kick", "after walking out")
        out = Path(a.summary).with_name(Path(a.summary).stem.replace("_summary", "") + "_vs_sim.png")
        fig.tight_layout()
        fig.savefig(out)
        print(f"\nsaved {out}")

        from plotstyle import INSIDE, OUTSIDE
        fig, ax = plt.subplots(figsize=(5.5, 3.6))
        ns = [n for n, *_ in sizes]
        ax.plot(ns, [j for _, j, _, _ in sizes], "o-", color=INSIDE, lw=2, label="time to join")
        ax.plot(ns, [k for _, _, k, _ in sizes], "s-", color=OUTSIDE, lw=2, label="time to kick a leaver")
        ax.set_xscale("log")
        ax.set_xticks(ns, [str(n) for n in ns])
        ax.minorticks_off()
        ax.set_ylim(0, max(k for _, _, k, _ in sizes) * 1.6)
        ax.set_xlabel("number of phones in the room")
        ax.set_ylabel("seconds")
        ax.legend(loc="upper left")
        title(ax, "Join and kick time vs. number of phones", f"simulator at the measured {ref_loss:.0%} loss: flat lines = size does not matter")
        out = Path(a.summary).with_name(Path(a.summary).stem.replace("_summary", "") + "_members.png")
        fig.savefig(out)
        print(f"saved {out}")


if __name__ == "__main__":
    main()

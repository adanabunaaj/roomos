"""
Door fix without new measurements: replay the real heard/missed chirps from a room test log
with a stricter join rule (M = 3 or 4 chirps in a row) and see what changes.

For each label it replays the roster rules (join after M heard in a row, drop after K misses)
on the exact chirp sequence the phone heard, and reports:
  - inside labels:  how long a join takes (average over every starting epoch)
  - outside labels: how often an outsider would get in, and how much of the time they stay in

Usage:
  python tools/replay_m.py results/room_test2.csv
  python tools/replay_m.py results/room_test2.csv --plot
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

T, K = 5, 3
MS = (2, 3, 4)


def sequences(path):
    """label -> list of heard (True/False), one per epoch, in time order."""
    seqs = defaultdict(list)
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r["event"] == "epoch" and r["pinned"] != "1" and r["label"]:
                seqs[r["label"]].append(r["heard"] == "1")
    return seqs


def replay(heard, M):
    """Run the roster on one chirp sequence. Returns (joins, epochs as member)."""
    member, streak, misses, joins, member_epochs = False, 0, 0, 0, 0
    for h in heard:
        if not member:
            streak = streak + 1 if h else 0
            if streak >= M:
                member, misses, joins = True, 0, joins + 1
        else:
            misses = 0 if h else misses + 1
            if misses >= K:
                member, streak = False, 0
        member_epochs += member
    return joins, member_epochs


def join_time(heard, M):
    """Average seconds until M heard in a row, starting from every epoch (None if never)."""
    times = []
    for start in range(len(heard)):
        streak = 0
        for i, h in enumerate(heard[start:]):
            streak = streak + 1 if h else 0
            if streak >= M:
                times.append((i + 1) * T)
                break
    return sum(times) / len(times) if times else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--plot", action="store_true")
    args = ap.parse_args()
    seqs = sequences(args.log)

    inside = [l for l in seqs if l.startswith("inside")]
    outside = [l for l in seqs if l.startswith("door closed")]
    rows = []

    print("Inside: average join time (s)")
    print(f"{'label':16}" + "".join(f"{'M=' + str(m):>8}" for m in MS))
    for l in sorted(inside):
        ts = [join_time(seqs[l], m) for m in MS]
        print(f"{l:16}" + "".join(f"{t:8.1f}" if t else f"{'never':>8}" for t in ts))
        rows += [(l, m, "join_s", t) for m, t in zip(MS, ts)]

    print("\nDoor closed: outsider joins in the test, and % of time let in")
    print(f"{'label':16}" + "".join(f"{'M=' + str(m):>14}" for m in MS))
    for l in sorted(outside):
        mins = len(seqs[l]) * T / 60
        cells = []
        for m in MS:
            j, e = replay(seqs[l], m)
            cells.append(f"{j} ({100 * e / len(seqs[l]):.0f}%)")
            rows += [(l, m, "joins", j), (l, m, "pct_in", 100 * e / len(seqs[l])), (l, m, "minutes", mins)]
        print(f"{l:16}" + "".join(f"{c:>14}" for c in cells) + f"   [{mins:.1f} min]")

    out = Path(args.log).with_name(Path(args.log).stem + "_replay_m.csv")
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["label", "M", "metric", "value"])
        w.writerows(rows)
    print(f"\nSaved {out}")

    if args.plot:
        plot(seqs, inside, outside, Path(args.log))


def plot(seqs, inside, outside, log):
    import matplotlib.pyplot as plt
    from plotstyle import INSIDE, OUTSIDE, title

    fig, ax = plt.subplots(figsize=(6, 4))
    join = [sum(join_time(seqs[l], m) for l in inside) / len(inside) for m in MS]
    near = [l for l in outside if not l.endswith("5m")]  # 5 m never leaked, so it would hide the effect
    pct = [sum(replay(seqs[l], m)[1] for l in near) / sum(len(seqs[l]) for l in near) * 100 for m in MS]
    x = range(len(MS))
    ax.bar([i - 0.2 for i in x], join, 0.4, color=INSIDE, label="inside: join time (s)")
    ax.bar([i + 0.2 for i in x], pct, 0.4, color=OUTSIDE, label="door closed, 1 to 3 m: % of time outsider is in")
    for i in x:
        ax.text(i - 0.2, join[i] + 0.5, f"{join[i]:.0f} s", ha="center", fontsize=9)
        ax.text(i + 0.2, pct[i] + 0.5, f"{pct[i]:.0f}%", ha="center", fontsize=9)
    ax.set_xticks(list(x), [f"M = {m}" for m in MS])
    ax.spines[["top", "right"]].set_visible(False)
    ax.set_ylim(0, max(join + pct) * 1.45)
    ax.legend(frameon=False, loc="upper left", fontsize=9)
    title(ax, "Stricter join rule: slower joins, fewer outsiders", "replay of the real room test log")
    out = log.with_name(log.stem + "_replay_m.png")
    fig.tight_layout()
    fig.savefig(out, dpi=160)
    print(f"Saved {out}")


if __name__ == "__main__":
    main()

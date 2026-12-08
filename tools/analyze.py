"""
Turn an evaluation log (from `python -m anchor.server --log ...`) into numbers.

For every test condition (the "label" column) and every phone it reports:
  - chirp loss: missed chirps / chirps it should have heard
  - join time:  seconds from the phone saying hello to becoming MEMBER
  - drop time:  seconds from the last chirp it heard to being dropped (EXPIRED)

Devices joined with "Join without mic" (pinned) are left out: they never hear chirps.

Usage:
  python tools/analyze.py results/run1.csv            # print the tables
  python tools/analyze.py results/run1.csv --plot     # also save the loss and join charts
It also writes results/run1_summary.csv: one row per position (loss, join and drop times).
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path


def load(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def analyze(rows):
    hello_epoch, hello_time, names = {}, {}, {}
    loss = defaultdict(lambda: [0, 0])  # (label, device) -> [missed, total]
    joins, drops = [], []
    state_before, last_heard = {}, {}

    for r in rows:
        dev, label, t = r["device"], r["label"] or "(no label)", float(r["time"])
        if r["name"]:
            names[dev] = r["name"]
        if r["event"] == "hello":
            hello_epoch[dev], hello_time[dev] = int(r["epoch"]), t
            state_before[dev] = "PENDING"
            continue
        if r["event"] != "epoch" or r["pinned"] == "1":
            continue
        epoch, heard, state = int(r["epoch"]), r["heard"] == "1", r["state"]

        # Chirp loss: count only epochs after the hello, while the phone is in the room or trying to join.
        # Outside the room we count every chirp: hearing one there is leakage.
        if epoch > hello_epoch.get(dev, -1) and (state_before.get(dev) != "EXPIRED" or is_outside(label)):
            loss[(label, dev)][1] += 1
            loss[(label, dev)][0] += not heard
        if heard:
            last_heard[dev] = t

        before = state_before.get(dev)
        if state == "MEMBER" and before == "PENDING" and dev in hello_time:
            joins.append((label, names.get(dev, dev[:6]), t - hello_time[dev]))
        if state == "EXPIRED" and before in ("MEMBER", "SUSPECT") and dev in last_heard:
            drops.append((label, names.get(dev, dev[:6]), t - last_heard[dev]))
        state_before[dev] = state
    return loss, joins, drops, names


def is_outside(label):
    l = label.lower()
    return "door" in l or "outside" in l


def group_and_distance(label):
    """'inside 3m' -> ('inside', 3.0), 'door open 5m' -> ('door open', 5.0). None if the label has no distance."""
    import re
    m = re.search(r"(\d+(?:\.\d+)?)\s*m\b", label.lower())
    if not m:
        return None
    group = label.lower().replace(m.group(0), "").strip() or "inside"
    return group, float(m.group(1))


SKIP = {"walking", "(no label)"}  # set the label to "walking" while you move between positions


def write_summary(path, loss, joins, drops, names):
    """One row per condition: loss, join times, drop times. Handy for report tables and compare_sim.py."""
    loss = {k: v for k, v in loss.items() if k[0] not in SKIP}
    joins = [j for j in joins if j[0] not in SKIP]
    drops = [d for d in drops if d[0] not in SKIP]
    by_label = {}
    for (label, dev), (missed, total) in loss.items():
        row = by_label.setdefault(label, {"label": label, "missed": 0, "chirps": 0, "joins_s": [], "drops_s": []})
        row["missed"] += missed
        row["chirps"] += total
    for label, _, secs in joins:
        by_label.setdefault(label, {"label": label, "missed": 0, "chirps": 0, "joins_s": [], "drops_s": []})["joins_s"].append(secs)
    for label, _, secs in drops:
        by_label.setdefault(label, {"label": label, "missed": 0, "chirps": 0, "joins_s": [], "drops_s": []})["drops_s"].append(secs)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["label", "where", "missed", "chirps", "loss", "joins", "join_mean_s", "drops", "drop_mean_s"])
        for r in by_label.values():
            mean = lambda xs: round(sum(xs) / len(xs), 2) if xs else ""
            w.writerow([r["label"], "outside" if is_outside(r["label"]) else "inside", r["missed"], r["chirps"],
                        round(r["missed"] / r["chirps"], 4) if r["chirps"] else "",
                        len(r["joins_s"]), mean(r["joins_s"]), len(r["drops_s"]), mean(r["drops_s"])])
    return list(by_label.values())


def plot_loss(rows, out):
    """Lines: % of chirps missed vs. distance, one line per place (inside, door open, door closed)."""
    from plotstyle import INSIDE, OUTSIDE, plt, title
    lines = {}
    for r in rows:
        gd = group_and_distance(r["label"]) if r["chirps"] else None
        if gd:
            lines.setdefault(gd[0], []).append((gd[1], 100 * r["missed"] / r["chirps"]))
    if not lines:
        return False
    colors = {"inside": INSIDE, "door open": OUTSIDE, "door closed": "#993556"}
    styles = {"inside": "o-", "door open": "s--", "door closed": "^-"}
    below = {"inside"}  # inside values go under the line, so they don't collide with lines near 0%
    fig, ax = plt.subplots(figsize=(6.2, 3.9))
    ends = []
    for group, pts in lines.items():
        pts.sort()
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        color = colors.get(group, "#888780")
        ax.plot(xs, ys, styles.get(group, "o-"), color=color, lw=2, ms=7)
        for x, y in pts:
            ax.annotate(f"{y:.0f}%", (x, y), xytext=(0, -22 if group in below else 9), textcoords="offset points",
                        ha="center", fontsize=9, color=color)
        ends.append([ys[-1], xs[-1], group if group == "inside" else f"outside, {group}", color])
    ends.sort()
    for i in range(1, len(ends)):  # keep the end-of-line names at least 9 points apart
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + 9)
    for y, x, name, color in ends:
        ax.annotate(name, (x, y), xytext=(14, 0), textcoords="offset points", va="center", fontsize=10, color=color)
    ax.set_xticks(sorted({p[0] for pts in lines.values() for p in pts}),
                  [f"{d:g} m" for d in sorted({p[0] for pts in lines.values() for p in pts})])
    ax.set_xlim(min(p[0] for pts in lines.values() for p in pts) - 0.5, max(p[0] for pts in lines.values() for p in pts) + 2.2)
    ax.set_ylim(-16, 112)
    ax.set_xlabel("distance from the anchor Mac")
    ax.set_ylabel("chirps missed (%)")
    title(ax, "Chirp loss vs. distance", "inside the room should be low, outside should be high")
    fig.savefig(out)
    plt.close(fig)
    return True


def plot_joins(rows, out, expected):
    """Per distance: a line from the fastest to the slowest join, and a dot at the average."""
    from plotstyle import INK, INSIDE, plt, title
    rows = [r for r in rows if r["joins_s"] and not is_outside(r["label"])]
    if not rows:
        return False
    names = [r["label"].replace("inside ", "") for r in rows]
    lo = [min(r["joins_s"]) for r in rows]
    hi = [max(r["joins_s"]) for r in rows]
    means = [sum(r["joins_s"]) / len(r["joins_s"]) for r in rows]
    fig, ax = plt.subplots(figsize=(max(4.5, 1.4 * len(rows)), 3.6))
    xs = range(len(names))
    ax.vlines(xs, lo, hi, color=INK, lw=1.5)                      # range: fastest to slowest
    ax.hlines(lo + hi, [x - 0.08 for x in xs] * 2, [x + 0.08 for x in xs] * 2, color=INK, lw=1.5)  # small caps
    ax.scatter(xs, means, color=INSIDE, s=80, zorder=3)          # average
    ax.set_xticks(list(xs), names)
    ax.set_xlim(-0.6, len(names) - 0.4)
    for i, m in enumerate(means):
        ax.annotate(f"{m:.1f} s", (i, m), xytext=(16, 0), textcoords="offset points", va="center", fontsize=10)
    ax.set_ylim(0, max(hi) * 1.25)
    ax.set_xlabel("distance from the anchor Mac (inside)")
    ax.set_ylabel("seconds to get in")
    n = min(len(r["joins_s"]) for r in rows)
    title(ax, "Time to join", f"dot = average of {n} joins, line = fastest to slowest")
    fig.savefig(out)
    plt.close(fig)
    return True


def main():
    p = argparse.ArgumentParser()
    p.add_argument("log", help="the CSV file written by the anchor")
    p.add_argument("--plot", action="store_true", help="save the charts next to the log")
    p.add_argument("--period", type=float, default=5.0, help="T used in the test, for the reference line")
    p.add_argument("--join-after", type=int, default=2, help="M used in the test, for the reference line")
    a = p.parse_args()
    loss, joins, drops, names = analyze(load(a.log))

    print("\nChirp loss")
    print(f"{'label':28} {'device':12} {'missed':>6} {'total':>6} {'loss':>7}")
    for (label, dev), (missed, total) in loss.items():  # in the order the tests were run
        print(f"{label:28} {names.get(dev, dev[:6]):12} {missed:6} {total:6} {missed / total:7.1%}")

    for title, items in (("Join time (hello -> MEMBER)", joins), ("Drop time (last chirp heard -> dropped)", drops)):
        print(f"\n{title}")
        for label, name, secs in items:
            print(f"{label:28} {name:12} {secs:6.1f} s")
        if not items:
            print("  (none in this log)")

    stem = Path(a.log).with_name(Path(a.log).stem)
    rows = write_summary(f"{stem}_summary.csv", loss, joins, drops, names)
    print(f"\nsaved {stem}_summary.csv (one row per position, for tables and compare_sim.py)")
    if a.plot:
        if plot_loss(rows, f"{stem}_loss.png"):
            print(f"saved {stem}_loss.png")
        else:
            print("no labels with a distance (like 'inside 3m'), so no loss chart")
        if plot_joins(rows, f"{stem}_join.png", a.period * a.join_after):
            print(f"saved {stem}_join.png")


if __name__ == "__main__":
    main()

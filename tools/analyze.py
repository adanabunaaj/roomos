"""
Turn an evaluation log (from `python -m anchor.server --log ...`) into numbers.

For every test condition (the "label" column) and every phone it reports:
  - chirp loss: missed chirps / chirps it should have heard
  - join time:  seconds from the phone saying hello to becoming MEMBER
  - drop time:  seconds from the last chirp it heard to being dropped (EXPIRED)

Devices joined with "Join without mic" (pinned) are left out: they never hear chirps.

Usage:
  python tools/analyze.py results/run1.csv            # print the tables
  python tools/analyze.py results/run1.csv --plot     # also save results/run1_loss.png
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
        if epoch > hello_epoch.get(dev, -1) and state_before.get(dev) != "EXPIRED":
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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("log", help="the CSV file written by the anchor")
    p.add_argument("--plot", action="store_true", help="save a bar chart of chirp loss per label")
    a = p.parse_args()
    loss, joins, drops, names = analyze(load(a.log))

    print("\nChirp loss")
    print(f"{'label':28} {'device':12} {'missed':>6} {'total':>6} {'loss':>7}")
    per_label = defaultdict(lambda: [0, 0])
    for (label, dev), (missed, total) in loss.items():  # in the order the tests were run
        print(f"{label:28} {names.get(dev, dev[:6]):12} {missed:6} {total:6} {missed / total:7.1%}")
        per_label[label][0] += missed
        per_label[label][1] += total

    for title, items in (("Join time (hello -> MEMBER)", joins), ("Drop time (last chirp heard -> dropped)", drops)):
        print(f"\n{title}")
        for label, name, secs in items:
            print(f"{label:28} {name:12} {secs:6.1f} s")
        if not items:
            print("  (none in this log)")

    if a.plot and per_label:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        labels = list(per_label)
        values = [100 * m / t for m, t in per_label.values()]
        fig, ax = plt.subplots(figsize=(max(5, 1.2 * len(labels)), 3.5))
        ax.bar(labels, values, color="#7F77DD")
        ax.set_ylabel("chirps missed (%)")
        ax.set_title("Chirp loss by condition")
        ax.spines[["top", "right"]].set_visible(False)
        plt.xticks(rotation=20, ha="right")
        out = Path(a.log).with_name(Path(a.log).stem + "_loss.png")
        fig.tight_layout()
        fig.savefig(out, dpi=200)
        print(f"\nsaved {out}")


if __name__ == "__main__":
    main()

"""
Scale test: how does messaging behave as the number of members N goes up?

For each N, the script joins N fake members (no sound, "Join without mic"),
opens a WebSocket for each, and has member 0 send messages to the whole room.
For every message it measures:
  - first:  time until the first member receives it
  - last:   time until the LAST member receives it (everyone has it)
  - ack:    time until the sender gets the anchor's ack
Then the fake members leave, and the next N starts.

Run it ON THE ANCHOR MAC while the server is running (it uses Join-without-mic,
which only works from the Mac):
  python tools/scale_test.py                       # N = 2 5 10 20 50, 50 messages each
  python tools/scale_test.py --sizes 2 10 50 --messages 100 --plot

The fake members run on the same Mac, so this measures the anchor's own work
(routing and fan-out), not Wi-Fi. Real phones measure Wi-Fi delay (see the test plan).
"""
import argparse
import asyncio
import csv
import json
import statistics
import sys
import time
from pathlib import Path

import aiohttp

BASE = "http://127.0.0.1:8080"


async def run_size(session, n, messages, gap):
    ids = [f"scale-{n}-{i}" for i in range(n)]
    tokens = {}
    for i, dev in enumerate(ids):  # join every fake member
        r = await session.post(BASE + "/api/fake", json={"deviceId": dev, "name": f"bot{i}"})
        tokens[dev] = (await r.json())["token"]

    received = {}  # message number -> list of receive times
    acks = {}
    sockets = []
    for dev in ids:
        ws = await session.ws_connect(BASE.replace("http", "ws") + "/ws/room")
        await ws.send_str(json.dumps({"type": "auth", "deviceId": dev, "token": tokens[dev]}))
        sockets.append(ws)

    async def listen(ws, is_sender):
        async for msg in ws:
            f = json.loads(msg.data)
            now = time.perf_counter()
            if f.get("type") == "message" and f.get("body", "").startswith("scale "):
                received.setdefault(int(f["body"].split()[1]), []).append(now)
            elif is_sender and f.get("type") == "ack":
                acks[f["seq"]] = now

    listeners = [asyncio.create_task(listen(ws, i == 0)) for i, ws in enumerate(sockets)]
    await asyncio.sleep(0.5)  # let every socket finish logging in

    sent = {}
    for k in range(1, messages + 1):
        sent[k] = time.perf_counter()
        await sockets[0].send_str(json.dumps({"type": "send", "to": "room", "seq": k, "body": f"scale {k}"}))
        await asyncio.sleep(gap)
    await asyncio.sleep(1.0)  # let the last messages arrive

    rows = []
    for k, t0 in sent.items():
        times = received.get(k, [])
        rows.append({
            "n": n, "msg": k, "got": len(times),
            "first_ms": round((min(times) - t0) * 1000, 3) if times else "",
            "last_ms": round((max(times) - t0) * 1000, 3) if times else "",
            "ack_ms": round((acks[k] - t0) * 1000, 3) if k in acks else "",
        })

    for t in listeners:
        t.cancel()
    for ws in sockets:
        await ws.close()
    for dev in ids:  # the fake members leave, so the room is empty for the next N
        await session.post(BASE + "/api/leave", json={"deviceId": dev, "token": tokens[dev]})
    return rows


def summary(rows, n):
    mine = [r for r in rows if r["n"] == n]
    last = [r["last_ms"] for r in mine if r["last_ms"] != ""]
    full = sum(r["got"] == n for r in mine)
    return {
        "n": n, "messages": len(mine), "everyone_got_it": full,
        "last_ms_median": round(statistics.median(last), 2) if last else None,
        "last_ms_p95": round(sorted(last)[int(0.95 * (len(last) - 1))], 2) if last else None,
        "ack_ms_median": round(statistics.median([r["ack_ms"] for r in mine if r["ack_ms"] != ""]), 2),
    }


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--sizes", type=int, nargs="+", default=[2, 5, 10, 20, 50], help="numbers of members to test")
    p.add_argument("--messages", type=int, default=50, help="messages per size")
    p.add_argument("--gap", type=float, default=0.05, help="seconds between messages")
    p.add_argument("--out", default="results/scale.csv")
    p.add_argument("--plot", action="store_true")
    a = p.parse_args()

    rows = []
    async with aiohttp.ClientSession() as session:
        for n in a.sizes:
            print(f"testing N = {n} ...")
            rows += await run_size(session, n, a.messages, a.gap)

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"\n{'N':>4} {'msgs':>5} {'all got it':>10} {'last ms (median)':>17} {'last ms (p95)':>14} {'ack ms (median)':>16}")
    sums = [summary(rows, n) for n in a.sizes]
    for s in sums:
        print(f"{s['n']:4} {s['messages']:5} {s['everyone_got_it']:10} {s['last_ms_median']:17} {s['last_ms_p95']:14} {s['ack_ms_median']:16}")
    print(f"\nall rows saved to {out}")

    if a.plot:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from plotstyle import INSIDE, OUTSIDE, plt, title
        ns = [s["n"] for s in sums]
        fig, ax = plt.subplots(figsize=(5.5, 3.6))
        ax.plot(ns, [s["last_ms_median"] for s in sums], "o-", color=INSIDE, label="median")
        ax.plot(ns, [s["last_ms_p95"] for s in sums], "o--", color=OUTSIDE, label="95th percentile")
        ax.set_xlabel("number of members")
        ax.set_ylabel("ms until everyone has it")
        ax.set_ylim(0, max(s["last_ms_p95"] for s in sums) * 1.3)
        ax.legend(loc="upper left")
        title(ax, "Message delay vs. number of members", "time for one message to reach every member, measured on the anchor")
        png = out.with_suffix(".png")
        fig.savefig(png)
        print(f"saved {png}")


if __name__ == "__main__":
    asyncio.run(main())

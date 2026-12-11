"""
Changes the test label every few minutes, so we don't have to go back to the Mac while outside.
Run it on the anchor Mac while the server runs with --log.

  python tools/label_schedule.py outside --say
"""
import argparse
import json
import subprocess
import time
import urllib.request

PLANS = {
    "outside": [
        ("door open 1m", "measure"), ("walking", "move to 3 m"), ("door open 3m", "measure"),
        ("walking", "move to 5 m"), ("door open 5m", "measure"),
        ("walking", "close the door, go to 1 m"), ("door closed 1m", "measure"),
        ("walking", "move to 3 m"), ("door closed 3m", "measure"),
        ("walking", "move to 5 m"), ("door closed 5m", "measure"),
    ],
}


def set_label(label):
    req = urllib.request.Request("http://localhost:8080/api/label", data=json.dumps({"label": label}).encode())
    urllib.request.urlopen(req).read()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("plan", choices=list(PLANS))
    p.add_argument("--minutes", type=float, default=2.0, help="time at each spot")
    p.add_argument("--walk", type=float, default=30, help="seconds to move between spots")
    p.add_argument("--start", type=float, default=20, help="seconds before the first spot, to walk out")
    p.add_argument("--say", action="store_true", help="the Mac says each step out loud")
    a = p.parse_args()

    steps = [("walking", "walk out to the first spot", a.start)]
    steps += [(lab, what, a.walk if lab == "walking" else a.minutes * 60) for lab, what in PLANS[a.plan]]
    for label, what, secs in steps:
        set_label(label)
        msg = f"{what}: {label}" if label != "walking" else what
        print(f"\n[{time.strftime('%H:%M:%S')}] {msg}  ({secs:.0f} s)")
        if a.say:
            subprocess.Popen(["say", msg])
        end = time.time() + secs
        while (left := end - time.time()) > 0:
            print(f"\r  {left:5.0f} s left", end="", flush=True)
            time.sleep(1)
    set_label("walking")
    print("\n\nDone. Come back in.")
    if a.say:
        subprocess.Popen(["say", "Done. Come back in."])


if __name__ == "__main__":
    main()

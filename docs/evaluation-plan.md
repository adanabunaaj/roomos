# RoomOS evaluation plan

Settings for every real test: T = 5 s, M = 2, K = 3, "Ultrasound, normal", same volume, same room.

| # | Test | Where | Time | Result for the slides |
|---|---|---|---|---|
| 1 | Simulator: choose T, M, K | Mac only | done | 2 charts (K trade-off, join time) |
| 2 | Phone in the room | Mac + iPhone | 45 min | Loss chart, join chart, real vs simulator chart |
| 3 | Offline | Apartment router | 20 min | Small table: ack times with and without Internet |
| 4 | Many members | Mac only | 10 min | Line chart: delay vs. room size |
| 5 | Several real phones (optional) | 3 to 5 phones | 30 min | Small table: ack times |

## Test 1: simulator (done)

```
python -m sim.sweep --loss 0.02,0.05,0.1,0.2,0.3 --runs 30 --out results/sweep
```
Re-run after test 2 if the measured loss is outside 2 to 30%.

## Test 2: phone in the room

**Start:** `python -m anchor.server --log results/room_test.csv`, open the anchor tab, Start chirping, join from the phone.

**Set a label** (second terminal on the Mac):
```
curl -X POST localhost:8080/api/label -d '{"label": "1m"}'
```

Distances are measured from the anchor Mac. Labels must look like `inside 3m`, `door open 3m`, `door closed 3m`.

**Inside, at 1m, 3m and 5m:** set the label (`inside 1m`, ...). Tap Leave, then Join the room, wait for "You're in!". Do that 10 times. Then leave the phone there for 2 minutes.

**Outside (timed):** you can't set labels from outside, so run `python tools/label_schedule.py outside --say` on the Mac right before you walk out. It changes the label every 2 minutes and the Mac says where to go next. The steps below are what it does.

**Outside, door open:** while still inside, set the label `door open 1m`, walk out to 1 m from the Mac (through the doorway) and wait 2 minutes. Then `door open 3m` and `door open 5m`, 2 minutes each.

**Outside, door closed:** close the door, then `door closed 1m`, `door closed 3m`, `door closed 5m`, 2 minutes each. Use the label `walking` whenever you move without measuring.

**Results:**
```
python tools/analyze.py results/room_test.csv --plot
python tools/compare_sim.py results/room_test_summary.csv --plot
```
Gives: `room_test_loss.png` (loss vs. distance, inside and outside), `room_test_join.png` (average join time per distance), `room_test_vs_sim.png` (real vs simulator), `room_test_members.png` (join and kick time vs. number of phones), and in the terminal: how often an outsider would get in.

## Test 3: offline

Mac and phone on the apartment Wi-Fi. Start the anchor, join, send 5 messages and note the ack times (Debug log on the phone). Unscrew the router's coax cable by hand, check google.com fails, send 5 more messages and note the ack times. Screen-record the phone. Screw the cable back in.

Result: a small table, ack time with vs. without Internet.

## Test 4: many members

With the anchor running on the Mac:
```
python tools/scale_test.py --plot
```
Gives `results/scale.png`. The fake members run on the Mac, so this measures the anchor's own work, not Wi-Fi.

## Test 5: several real phones (optional)

3 to 5 people join by chirp, send messages and one whisper. Note ack times from each phone's Debug log.

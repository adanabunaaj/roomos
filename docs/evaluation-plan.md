# RoomOS evaluation plan

Each test below says what it measures, what you need, the exact steps, and what to save for the report. Real devices measure what only the physical world can show (sound, Wi-Fi). The simulator and the scale script cover what is too slow or too big to do by hand.

Total time: about 5 hours. Only test 4 needs other people.

## Before any test

1. Mac and phone on the same Wi-Fi (MIT SECURE works). Headphones unplugged.
2. Start the anchor with logging on. Use a new file name for each session:
   ```
   python -m anchor.server --log results/chirp_tests.csv
   ```
3. Open `http://localhost:8080/anchor`, click **Start chirping**. If you hear nothing in an audible mode, open the tab in a new window.
4. To name the condition you are about to test, run this on the Mac (in a second terminal):
   ```
   curl -X POST localhost:8080/api/label -d '{"label": "1m"}'
   ```
   Every chirp after that is saved under that label. Wait one or two chirps after changing the label before you start counting.
5. When you are done, stop the server (Ctrl+C) and run:
   ```
   python tools/analyze.py results/chirp_tests.csv --plot
   ```

## Test 1: chirp loss (real phone)

**Measures:** how often a phone misses a chirp, in different conditions. This is the most important number: it decides the best K.

**Needs:** your Mac and iPhone. About 1 hour.

**Steps:** join from the phone (`https://<Mac IP>:8443/chat`). Then for each condition below: set the label, leave the phone in place for **2 minutes** (24 chirps), then move on. Keep the anchor's volume the same unless the condition says otherwise.

| Label | Condition |
|---|---|
| `1m` | phone 1 m from the Mac, on a table |
| `3m` | 3 m away |
| `5m` | 5 m away (or the far side of the room) |
| `3m pocket` | 3 m, phone in a pocket |
| `3m low volume` | 3 m, anchor volume slider at about 25% |
| `3m talking` | 3 m, people talking or music playing nearby |
| `door open outside` | phone just outside the room, door open |
| `door closed outside` | phone just outside, door closed |

The last two show "leakage": a phone outside should miss most chirps. High loss there is good.

**Save:** the loss table and `results/chirp_tests_loss.png` from `analyze.py`. Photos of the room and the distances help the report.

## Test 2: join and drop time (real phone)

**Measures:** how long it takes to get in, and how long until someone who walked out loses access.

**Needs:** your Mac and iPhone. About 20 minutes (can run in the same log as test 1).

**Steps:**
1. Label `join`. On the phone, reload and tap **Join the room**. Wait for "You're in!". Repeat 5 times.
2. Label `walk out`. Walk out of the room and wait until the phone shows "The room can't hear you". Walk back in. Repeat 5 times.

**Expected** (T = 5 s, M = 2, K = 3): join in about 10–15 s, dropped about 15–20 s after the last chirp heard.

**Save:** the join and drop times from `analyze.py`. Compare them with the simulator in test 6.

## Test 3: offline (real phone)

**Measures:** that RoomOS works with no Internet at all (local vs cloud).

**Needs:** a Wi-Fi router whose Internet cable can be unplugged (the apartment router: unscrew the coax by hand). About 20 minutes. Mac Internet Sharing does not work on this Mac.

**Steps:** connect Mac and phone to the router's Wi-Fi, start the anchor, join once with Internet. Unplug the Internet. Check google.com fails on the phone. Chat between the phone and a Mac tab, and walk out and back in. Screen-record the phone.

**Save:** the screen recording and one screenshot of the chat with no Internet.

## Test 4: multiple real devices

**Measures:** that several real phones can join and chat at once, and the real delay over Wi-Fi.

**Needs:** 3–5 phones (Gabi and 1–2 friends). About 30 minutes.

**Steps:** everyone joins by chirp. Each person sends a few room messages and one whisper. One person walks out and back. On each phone, open **Debug log** and note the ack times (ms) of a few messages. Then open `http://localhost:8080/api/stats` on the Mac and save what it shows.

**Save:** a photo of the phones, the ack times, the `/api/stats` output.

## Test 5: messaging at scale (script)

**Measures:** how the anchor handles many members: time until every member has a message, for N = 2, 5, 10, 20, 50.

**Needs:** only the Mac, with the anchor running. About 10 minutes.

**Steps:**
```
python tools/scale_test.py --plot
```

**Save:** the printed table and `results/scale.png`. Note: the fake members run on the Mac itself, so this measures the anchor's own work, not Wi-Fi. Test 4 gives the Wi-Fi delay.

## Test 6: parameters T, K, M (simulator)

**Measures:** the trade-off between joining fast, dropping leavers fast, and not dropping people by mistake, for many settings.

**Needs:** only the Mac. About 30 minutes.

**Steps:** use the real loss rates from test 1 (for example 0.02 at 1 m, 0.1 at 3 m, 0.3 in a pocket):
```
python -m sim.sweep --loss 0.02,0.1,0.3 --out results/sweep
```

**Save:** `results/sweep/tradeoff.png` and `results/sweep/join_latency.png`, plus one sentence on which K and T fit the measured loss.

## Checklist for the report

- [ ] Loss table and chart (test 1)
- [ ] Join and drop times, real vs simulated (tests 2 and 6)
- [ ] Offline recording (test 3)
- [ ] Multi-device photo and Wi-Fi ack times (test 4)
- [ ] Scale chart (test 5)
- [ ] Sweep charts and chosen T, K, M (test 6)

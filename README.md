# RoomOS

6.5820 project (Gabriela Miranda, Adan Abu Naaj). 

This README covers the **presence side**: how a device proves it is in the room and how the anchor keeps the member list. The code is built and tested on a real Mac and iPhone. The current version tests connection over server, anchor playing chirps, phones listening to chirps, and proof of presence for a device based on room id and random code. Next step is adding and managing the members list.

*Update:* the member list, a simulator and the **messaging side** (how members talk once they are in) are now in too. They are described after the presence side, further down.

## How it works

1. **The anchor chirps.** Every T seconds (an *epoch*) the anchor picks a fresh random code and plays it as a short ultrasound chirp, for example `r1k7m2x9` (room id `r1` plus a 6-character code).
2. **Phones decode it.** A phone that is in the room hears the chirp, decodes the code, and sends it back to the anchor over the same Wi-Fi (I used eduroam for testing).
3. **The anchor checks it.** Only the current epoch's code is accepted. A code can only be known by hearing it, so a valid code is evidence the phone is in the room. Old codes are rejected, so a recording is useless.
4. **Membership follows from that.** A device joins after M (Suggestion: 2) heard chirps in a row and is dropped after K (Suggestion: 3) missed chirps in a row.

The sound is encoded and decoded by [ggwave](https://github.com/ggerganov/ggwave) (v0.4.0, MIT license).

## Setup 

Needs Python 3.10 or newer.

```
git clone git@github.com:adanabunaaj/roomos.git
cd roomos
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run it

```
source .venv/bin/activate
python -m anchor.server
```

The server prints the addresses to open. There are two gateways into the same server:

| Who | Address | Why |
|---|---|---|
| The anchor Mac itself | `http://localhost:8080/anchor` | Plain HTTP is fine on localhost |
| Phones | `https://<the Mac's IP>:8443/` | Phones only allow the mic on HTTPS |

Then:

1. On the Mac, open `http://localhost:8080/anchor` and click **Start chirping**.
2. On the phone, open `https://<the Mac's IP>:8443/`, type a name, tap **Join the room**, and allow the mic.
3. The phone's log shows `heard r1... -> valid` every 5 seconds, and the anchor tab's log shows the same proofs arriving.

Settings are command-line options, for example `python -m anchor.server --period 3 --drop-after 2`:

| Option | Meaning | Default |
|---|---|---|
| `--period` | T: seconds between chirps | 5 |
| `--join-after` | M: heard chirps in a row to join | 2 |
| `--drop-after` | K: missed chirps in a row to be dropped | 3 |
| `--window` | W: how many recent epochs' codes are accepted | 1 |
| `--room` | Room id at the start of every chirp | `r1` |
| `--ip` | The Mac's Wi-Fi address, if auto-detection picks the wrong one | auto |
| `--strict-delivery` | Deliver messages to MEMBER devices only, not SUSPECT ones (see below) | off |


## What is in the repo

| File | What it does |
|---|---|
| `anchor/server.py` | Starts the web server (HTTPS for phones, HTTP for the Mac) and lists the pages |
| `anchor/certificate.py` | Finds the Mac's Wi-Fi address and makes the self-signed HTTPS certificate |
| `anchor/codes.py` | Epoch codes: makes a fresh random code each epoch and checks codes sent back. |
| `anchor/beacon.py` | The clock: starts a new epoch every T seconds and tells the anchor tab to chirp |
| `anchor/detector.py` | Receives the codes phones heard and records who heard which epoch |
| `anchor/roster.py` | Membership Manager: turns heard/missed chirps into PENDING / MEMBER / SUSPECT / EXPIRED |
| `anchor/router.py` | Message Router: one WebSocket per device, delivers room messages and DMs to members only |
| `web/anchor.html` | The anchor tab: plays each chirp, shows proofs and the device table |
| `web/join.html` | The page phones open: listens for chirps and sends each code to the anchor |
| `web/chat.html` | The demo app: room chat and whispers (DMs), built on roomos.js |
| `web/roomos.js` | The Room API for pages: `RoomOS.join()`, `room.send()`, `room.sendTo()`, events |
| `web/audio.js` | Our wrapper around ggwave: `play(text)` and `listen(onText)` |
| `web/ggwave.js` | The ggwave library, unchanged |
| `web/style.css` | Shared styles for every page |
| `web/test.html` | Manual chirp test: one device sends a text, another decodes it |
| `web/mic.html` | Checks that a phone can reach the server over HTTPS and use its mic |
| `sim/model.py` | Simulator: N virtual clients, fake epochs, the real Roster, metrics |
| `sim/run.py` | One simulated room with an epoch-by-epoch trace |
| `sim/sweep.py` | Sweeps T, M, K and loss rate; writes `results/sweep.csv` and figures |
| `results/` | Figures and CSV from the last sweep |

## Design decisions so far

| Decision | Why |
|---|---|
| Python for the anchor, JavaScript for the pages | We are more comfortable in Python. The pages must be JavaScript because the browser does the decoding |
| The chirp is played by a browser tab on the Mac | It reuses the same ggwave code as the phones, so no Python audio libraries are needed |
| Phones talk to the anchor with plain HTTPS requests, not a WebSocket | Request and reply fits "here is a code, what is my state". It also avoids relying on WebSockets over a self-signed certificate on iPhones, which we have not tested |
| Self-signed certificate | Phones need HTTPS for the mic. A one-time warning is acceptable |
| Chirp payload is the room id plus 6 random characters | Short chirps decode more reliably. About 887 million possible codes, each valid for one epoch |
| Only the current epoch's code is accepted (W = 1) | Proofs arrive well inside the epoch (see measurements), so a longer window only helps replays |
| Starting values T = 5 s, M = 2, K = 3 | Guesses to be replaced by the parameter tuning |
| Misses must be consecutive to drop a device | One heard chirp resets the count, so occasional misses never remove a device |
| Only the Mac itself can open the anchor tab's connection | Otherwise a device outside the room could read the codes directly |
| A SUSPECT state between MEMBER and EXPIRED | One missed chirp should not interrupt the chat, but the anchor should know the device may be gone. Whether SUSPECT devices still get messages is a knob (`--strict-delivery`) |
| Messages go over one WebSocket per device, proofs stay on HTTPS | Messages need push; proofs do not. If wss through the self-signed certificate fails on a phone, membership still works and only the chat is affected |
| Fan-out is unicast from the anchor | A web page cannot send Wi-Fi multicast, and peer relay would need WebRTC. The evaluation measures how unicast scales with the number of members |
| Devices registered by hand are "pinned" | This is the proposal's stationary device: a member until removed, never dropped for missing chirps. Also how we test the chat with no sound |

## Measurements so far

All with a MacBook's built-in speaker and one iPhone on Safari. These are small samples, not a proper evaluation.

- A chirp lasts **1.64 s** (8-character payload, ggwave normal speed).
- A phone's proof reaches the anchor **1.6 to 2.0 s** into the epoch. So T cannot go much below 3 s.
- **Ultrasound decodes reliably:** 11 of 11 next to the laptop, and at most one miss in 11 while walking out to about 4 m.
- Ultrasound is faintly audible as a low hiss close to the laptop.

---

# Membership

The roster (`anchor/roster.py`) gives every device that said hello one of four states:

| State | Meaning |
|---|---|
| `PENDING` | Said hello, not admitted yet. Needs M heard chirps in a row |
| `MEMBER` | In the room |
| `SUSPECT` | Was a member and missed the last chirp(s). Still counts as present, on probation |
| `EXPIRED` | Missed K chirps in a row and was dropped. Needs M fresh hits to come back |

```
PENDING --hits >= M--> MEMBER --misses >= S--> SUSPECT --misses >= K--> EXPIRED
                         ^                        |                        |
                         +--------one hit---------+        hits >= M ------+
```

A heard chirp resets the miss count and a missed chirp resets the hit count, so "in a row" is literal. S (`suspect_after`) is 1 unless changed in code. An epoch's hits and misses are counted when its code stops being accepted, so the roster learns about a miss one period late: a device that walks out is dropped between K·T and (K+1)·T seconds later (15 to 20 s with the defaults), and a device that walks in is admitted M·T after its first chirp (10 s).

The anchor tab's device table now fills in, and the phone's label changes between "Listening", "In the room", "Reconnecting" and "Not in the room".

# Messaging

Once admitted, a device talks through `anchor/router.py`:

- Every device keeps one WebSocket open to the anchor at `/ws/room`, opened right after hello. The anchor pushes the device's own state changes and the member list over it, so pages never poll.
- `room.send(text)` goes to everyone admitted (including the sender, so all screens show the same order). `room.sendTo(deviceId, text)` goes to one device. The sender gets an ack with how many devices received it.
- Admitted means `MEMBER` or `SUSPECT`. With `--strict-delivery` it means `MEMBER` only.
- When the roster drops a device, the router sends it a last state frame and closes its socket. It can reconnect, but gets nothing until it re-earns `MEMBER` through chirps.
- `room.ping()` measures the round trip to the anchor. `GET /api/stats` on the Mac shows message counters and fan-out timings.

Pages use the Room API in `web/roomos.js`:

```js
const room = await RoomOS.join({ name: "Adan's phone" });   // from a tap: starts the mic, says hello, opens the socket
room.send("hello everyone");
room.sendTo(deviceId, "just you");
room.members();            // [{deviceId, name, state}]
room.state();              // PENDING | MEMBER | SUSPECT | EXPIRED
room.leave();
room.on("message",      (msg) => ...);      // {id, from, fromName, to, seq, body, ts}
room.on("memberJoined", (member) => ...);
room.on("memberLeft",   (member) => ...);
room.on("state",        (state) => ...);
```

## Run the chat

```
python -m anchor.server
```

- **No phone needed:** open `http://localhost:8080/chat` in two or three tabs (private windows get their own device id), type a name, click **Join without mic**. This registers the tab by hand through `/api/fake`, which only works from the anchor Mac. Tap a name to whisper to that person, tap again to talk to the room.
- **With phones:** `https://<the Mac's IP>:8443/chat`, **Join the room**, allow the mic. The bird's rings fill as chirps are heard; after M of them the chat opens. Walk out of the room and it goes yellow (suspect) then grey (dropped).
- To drop a tab by hand: `curl -s -X POST localhost:8080/api/fake -H 'Content-Type: application/json' -d '{"deviceId":"<id from the anchor tab>","state":"EXPIRED"}'`.

Not yet tested: iPhone Safari opening the WebSocket (`wss://`) through the self-signed certificate. If the phone's debug log shows the socket closing repeatedly, the fallback plan is HTTPS long-polling in roomos.js; membership is unaffected either way.

# Simulator

The simulator runs N virtual clients against the real roster with no sound, no network and no real time. Each epoch every client "hears" the chirp with probability `p_hear` while inside and `p_hear_outside` while outside, and the set of hearers goes to the same `Roster.close_epoch()` the anchor uses.

```
python -m sim.run --trace                                      # 6 clients, half walk out at epoch 30
python -m sim.run --clients 10 --loss 0.2 --drop-after 4 --out-at 40 --back-at 70 --epochs 100 --trace
python -m sim.sweep                                            # ~30 s: results/sweep.csv + two figures
python -m sim.sweep --periods 5 --join-after 2 --drop-after 1,2,3,4,5,6 --loss 0.05,0.1,0.15 --runs 50
```

Trace legend: `.` pending, `M` member, `s` suspect, `x` expired; `I`/`o` the client is inside/outside; `*` it heard that chirp.

Metrics (in seconds, given T): join latency (walk in → `joined`), revocation latency (walk out → `dropped`, mean/p95/max), false drops per client-hour (dropped while actually inside), availability (share of inside-epochs counted present), false presence (share of outside-epochs still counted present).

## Simulated results so far

T = 5 s, M = 2, independent misses at the ~10 % chirp loss measured above:

| K | Revocation (s) | False drops per client-hour |
|---|---|---|
| 1 | 5 | 58 |
| 2 | 9.5 | 6.1 (one wrong kick every 10 min) |
| 3 | 14.4 | 0.63 (one every 95 min) |
| 4 | 19.3 | 0.05 (one every 20 h) |
| 5 | 24.3 | 0.00 |

Each +1 on K buys about 10× fewer false kicks for T more seconds of revocation latency. At 2 % loss K = 3 is already clean; at 30 % nothing below K = 5 is usable. So the real lever is the acoustic loss rate (volume, mode, distance), which is what the real measurements have to pin down. The model assumes misses are independent; real misses are bursty (phone in a pocket, someone talking over the chirp), which hurts small K more than this predicts.

Figures: `results/tradeoff.png` (revocation latency vs. false drops, one curve per loss rate, K labelled) and `results/join_latency.png` (join latency vs. T for each M).

# Still to do

- Real measurements: chirp loss rate vs. distance, volume, ultrasound/audible, door open/closed, phone in a pocket. This number drives everything in the table above.
- Delivery latency and loss vs. number of members (2 to 20) with real phones, using `room.ping()` and `/api/stats`.
- Test `wss://` on iPhone Safari.
- Demo flow: audience joins through the chirp, room message and a whisper, someone walks out and loses access, cut the Internet and keep going.
- Extension if there is time: adaptive chirp rate.
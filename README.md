# RoomOS

6.5820 project (Gabi Miranda, Adan Abu Naaj). 

This README covers the **presence side**: how a device proves it is in the room and how the anchor keeps the member list. The code is built and tested on a real Mac and iPhone. The current version tests connection over server, anchor playing chirps, phones listening to chirps, and proof of presence for a device based on room id and random code. Next step is adding and managing the members list.

## How it works

1. **The anchor chirps.** Every T seconds (an *epoch*) the anchor picks a fresh random code and plays it as a short ultrasound chirp, for example `r1k7m2x9` (room id `r1` plus a 6-character code).
2. **Phones decode it.** A phone that is in the room hears the chirp, decodes the code, and sends it back to the anchor over the same Wi-Fi (I used eduroam for testing).
3. **The anchor checks it.** Only the current epoch's code is accepted. A code can only be known by hearing it, so a valid code is evidence the phone is in the room. Old codes are rejected, so a recording is useless.
4. **Membership follows from that.** A device joins after M (Suggestion: 2) heard chirps in a row and is dropped after K (Suggestion: 3) missed chirps in a row.

The sound is encoded and decoded by [ggwave](https://github.com/ggerganov/ggwave) (v0.4.0, MIT license).

## Setup (10 minutes)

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


## What is in the repo

| File | What it does |
|---|---|
| `anchor/server.py` | Starts the web server (HTTPS for phones, HTTP for the Mac) and lists the pages |
| `anchor/certificate.py` | Finds the Mac's Wi-Fi address and makes the self-signed HTTPS certificate |
| `anchor/codes.py` | Epoch codes: makes a fresh random code each epoch and checks codes sent back. |
| `anchor/beacon.py` | The clock: starts a new epoch every T seconds and tells the anchor tab to chirp |
| `anchor/detector.py` | Receives the codes phones heard and records who heard which epoch |
| `web/anchor.html` | The anchor tab: plays each chirp, shows proofs and the device table |
| `web/join.html` | The page phones open: listens for chirps and sends each code to the anchor |
| `web/audio.js` | Our wrapper around ggwave: `play(text)` and `listen(onText)` |
| `web/ggwave.js` | The ggwave library, unchanged |
| `web/test.html` | Manual chirp test: one device sends a text, another decodes it |
| `web/mic.html` | Checks that a phone can reach the server over HTTPS and use its mic |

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

## Measurements so far

All with a MacBook's built-in speaker and one iPhone on Safari. These are small samples, not a proper evaluation.

- A chirp lasts **1.64 s** (8-character payload, ggwave normal speed).
- A phone's proof reaches the anchor **1.6 to 2.0 s** into the epoch. So T cannot go much below 3 s.
- **Ultrasound decodes reliably:** 11 of 11 next to the laptop, and at most one miss in 11 while walking out to about 4 m.
- Ultrasound is faintly audible as a low hiss close to the laptop.


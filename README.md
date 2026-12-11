# RoomOS

6.5820 Computer Networks, Fall 2026. Gabriela Miranda and Adan Abu Naaj.

RoomOS makes the physical room the access-control boundary. A laptop in the room, the anchor, plays a near-ultrasonic chirp every T seconds with the room id and a fresh random code. A device in the room decodes the chirp with its microphone and sends the code back to the anchor over the local network. A device is admitted after M chirps heard in a row and dropped after K missed in a row. Admitted devices chat through the anchor over a WebSocket, with room messages and whispers (direct messages).

RoomOS only needs a local network and keeps working without the Internet. Devices only run a web page, so nothing needs to be installed. We use T = 5 s, M = 2 and K = 3. Chirps are sent with [ggwave](https://github.com/ggerganov/ggwave).

## Setup

Needs Python 3.10 or newer.

```
git clone git@github.com:adanabunaaj/roomos.git
cd roomos
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```
python -m anchor.server
```

1. On the anchor Mac, open `http://localhost:8080/anchor` and click **Start chirping**.
2. On each phone (same Wi-Fi as the Mac), open `https://<Mac IP>:8443/chat`, accept the certificate, type a name, tap **Join the room** and allow the microphone. The server prints the exact link when it starts.
3. After two chirps the phone is in the room. Walk out and it is dropped after three missed chirps.

Phones need HTTPS to use the microphone, so the anchor makes a self-signed certificate that each phone accepts once.

Main options (for example `python -m anchor.server --period 3 --drop-after 4`):

| Option | Meaning | Default |
|---|---|---|
| `--period` | T, seconds between chirps | 5 |
| `--join-after` | M, chirps heard in a row to join | 2 |
| `--drop-after` | K, chirps missed in a row to be dropped | 3 |
| `--room` | Room id at the start of every chirp | `r1` |
| `--ip` | The Mac's Wi-Fi address, if auto-detection picks the wrong one | auto |
| `--log` | Write proofs and membership changes to a CSV | off |

## Repo

| Folder | What is in it |
|---|---|
| `anchor/` | The anchor server: chirp codes, proofs, membership (`roster.py`) and the message router (`router.py`) |
| `web/` | The pages: anchor tab, chat page, and `roomos.js` (the Room API) |
| `sim/` | Simulator with N virtual devices at a chosen chirp-loss rate, used to choose T, M and K |
| `tools/` | Scripts for the evaluation: log analysis, scale test, door replay |
| `results/` | Logs and figures from our tests |

## Simulator

```
python -m sim.run --trace     # one simulated room, epoch by epoch
python -m sim.sweep           # sweeps T, M, K and chirp loss
```

## Results

- Inside the room, a phone misses 2 to 7% of chirps. Behind a closed door it misses 46 to 88%, but with the door open almost none.
- A phone joins in about 7 to 11 s and is dropped about 15 s after it walks out.
- The anchor delivers a room message to 50 members in about 2.2 ms.
- Chat works the same with and without an Internet connection.

The full results are in our report.

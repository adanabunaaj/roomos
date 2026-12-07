"""
RoomOS Anchor Server
Run: python -m anchor.server
Then: on this Mac open http://localhost:8080/anchor
      on a phone open    https://<this Mac's Wi-Fi address>:8443/

Two gateways into the same server: 
1) HTTPS on the Wi-Fi (port 8443): for phones. Phones need HTTPS for the mic.
2) HTTP on localhost (port 8080): for the anchor tab on this Mac. 
    Browsers treat localhost as secure, so no certificate warning here.
"""

import argparse
import asyncio
import ssl
from pathlib import Path
from aiohttp import web 

from . import certificate as certs

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

def page(filename: str):
    """Make a function that answers a browser request by sending one HTML file.
    Example: page("mic.html") returns a handler that sends web/mic.html.
    """
    async def handler(request: web.Request) -> web.FileResponse:
        return web.FileResponse(WEB_DIR / filename, headers={"Cache-Control": "no-store"})
    
    return handler


async def no_favicon(request: web.Request) -> web.Response:
    return web.Response(status=204)

def is_local(request: web.Request) -> bool:
    """True if the request comes from this Mac itself (not from a phone). """
    peer = request.transport.get_extra_info("peername") if request.transport else None
    return bool(peer) and peer[0] in ("127.0.0.1", "::1") #returns true if this is the same machine


@web.middleware
async def no_cache(request: web.Request, handler):
    """Tell browsers never to keep old copies of our pages and scripts."""
    response = await handler(request)
    if not response.prepared:
        response.headers["Cache-Control"] = "no-store"
    return response


def build_app(args: argparse.Namespace) -> web.Application:
    """Create the web app and say which address shows which page."""
    app = web.Application(middlewares=[no_cache])
    
    app["args"] = args

    # Routes: 
    app.router.add_get("/mic", page("mic.html"))  # mic + HTTPS check
    app.router.add_get("/test", page("test.html"))  # chirp send/listen test
    app.router.add_get("/anchor", page("anchor.html"))  # plays the chirps
    app.router.add_get("/", page("join.html"))  # what phones open
    app.router.add_get("/chat", page("chat.html"))
    #  /static/ :
    app.router.add_static("/static", WEB_DIR)
    app.router.add_get("/favicon.ico", no_favicon)

    from . import beacon
    beacon.setup(app)  # add the beacon to the app and start its clock

    from . import detector
    detector.setup(app)

    from . import roster
    roster.setup(app)

    from . import router
    router.setup(app)

    if args.log:  # evaluation log, see anchor/evallog.py
        from . import evallog
        evallog.setup(app, args.log)

    return app


def parse_args(argv=None) -> argparse.Namespace:
    """Define the settings you can pass when starting the server.

    Example: python -m anchor.server --period 3 --drop-after 2
    Anything you leave out uses the default shown below.
    """
    p = argparse.ArgumentParser(description="RoomOS anchor")
    p.add_argument("--ip", default=None, help="this Mac's Wi-Fi address (auto-detected if omitted)")
    p.add_argument("--https-port", type=int, default=8443)
    p.add_argument("--http-port", type=int, default=8080)
    p.add_argument("--room", default="r1", help="room id, sent at the start of every chirp")
    
    # The protocol parameters. 
    p.add_argument("--period", type=float, default=5.0, help="T: seconds between chirps")
    p.add_argument("--window", type=int, default=1, help="W: how many recent epochs' codes are accepted")
    p.add_argument("--join-after", type=int, default=2, help="M: heard chirps in a row to join")
    p.add_argument("--drop-after", type=int, default=3, help="K: missed chirps in a row to be dropped")
    p.add_argument("--suspect-after", type=int, default=1, help="S: missed chirps in a row before a member is SUSPECT")
    p.add_argument("--log", default=None, help="write an evaluation log to this CSV file (e.g. results/run1.csv)")
    p.add_argument("--strict-delivery", action="store_true", help="deliver to MEMBER only, not SUSPECT")
    return p.parse_args(argv)


def main(argv=None) -> None:
    """
    Start everything. 
    Run: python -m anchor.server
    """
    args = parse_args(argv)

    ip = args.ip or certs.lan_ip()

    cert_file, key_file = certs.ensure_certificates(ip)

    #Load the certificate into an "SSL context": the object that encrypts connections.
    ssl_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ssl_ctx.load_cert_chain(cert_file, key_file)

    app = build_app(args)

    async def run():
        # The runner is what listens for browsers and passes requests to the app.
        runner = web.AppRunner(app)
        await runner.setup()

        # Gateway 1: HTTPS for phones.
        # "0.0.0.0" means "accept connections from any device on the network".
        await web.TCPSite(runner, "0.0.0.0", args.https_port, ssl_context=ssl_ctx).start()

        # Gateway 2: plain HTTP for this Mac only.
        # "127.0.0.1" means "accept connections only from this same machine".
        await web.TCPSite(runner, "127.0.0.1", args.http_port).start()

        print("RoomOS anchor is running.")
        print(f"  Anchor tab (this Mac): http://localhost:{args.http_port}/anchor")
        print(f"  Phones:                https://{ip}:{args.https_port}/")
        print(f"  Mic check:             https://{ip}:{args.https_port}/mic")
        print(f"  Chirp test:            https://{ip}:{args.https_port}/test")
        print("Press Ctrl+C to stop.")
        try:
            await asyncio.Event().wait()
        finally:
            await runner.cleanup()

    try:
        asyncio.run(run())   
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
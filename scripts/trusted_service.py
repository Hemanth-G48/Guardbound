#!/usr/bin/env python3
"""Trusted service host: creates the authenticated pipe and serves fixed ops."""
from __future__ import annotations

import argparse
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT, ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from guardbound.trust import ipc, service  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--init-secret", action="store_true",
        help="Create or rotate the DPAPI-protected client secret and exit.")
    parser.add_argument(
        "--seconds", type=float, default=0.0,
        help="Serve for this long, then exit (0 = until Ctrl-C).")
    args = parser.parse_args(argv)

    ipc._windows()  # fail fast on unsupported platforms
    if args.init_secret:
        ipc.ensure_client_secret()
        print("client secret initialised (DPAPI-protected)")
        return 0

    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    if args.seconds:
        threading.Timer(args.seconds, stop.set).start()
    print(f"serving {ipc._pipe_path()} (dacl: {ipc.current_user_sid()} only)")
    try:
        ipc.serve(service.handle, stop_event=stop, secret=secret)
    except KeyboardInterrupt:
        stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

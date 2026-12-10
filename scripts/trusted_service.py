#!/usr/bin/env python3
"""Trusted service host: creates the authenticated pipe and serves fixed ops.

Phase 140: serving requires the operator-provisioned trust configuration
(pinned anchor, service key, service/client identities, evidence and replay
state). If it is absent the host exits without creating a listener; there is no
unprovisioned fallback that executes operations.
"""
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
from guardbound.trust.runtime import (  # noqa: E402
    TrustBoundaryError,
    runtime_from_environment,
)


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

    try:
        runtime = runtime_from_environment()
    except TrustBoundaryError as exc:
        print(f"refusing to serve: {exc}", file=sys.stderr)
        return 2

    secret = ipc.ensure_client_secret()
    stop = threading.Event()
    if args.seconds:
        threading.Timer(args.seconds, stop.set).start()
    policy = ipc.PeerPolicy(
        frozenset(runtime.config.allowed_client_sids),
        runtime.config.service_identity,
    )
    print(
        f"serving {ipc._pipe_path()} as {runtime.config.service_identity} "
        f"for clients {sorted(runtime.config.allowed_client_sids)}")
    try:
        ipc.serve(
            service.handle, stop_event=stop, secret=secret,
            peer_policy=policy)
    except KeyboardInterrupt:
        stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

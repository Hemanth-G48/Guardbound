"""Command line: ``python -m guardbound.sequential --out NEW_FILE.jsonl``.

Mock and dry-run only. The output file must not already exist, so existing records are never overwritten.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .dry_run import run_dry_run

DEFAULT_CONFIG = Path(__file__).resolve().parents[3] / "configs/sequential/nbf_laya_sequential_mock.yaml"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m guardbound.sequential", description=__doc__)
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="sequential mock configuration")
    parser.add_argument("--out", required=True, help="NEW JSONL path for the decision trace (must not exist)")
    args = parser.parse_args(argv)
    summary = run_dry_run(args.config, args.out)
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())

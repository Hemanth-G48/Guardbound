"""Allow ``python -m laya_ext`` as an alias for the CLI module."""
from __future__ import annotations

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())

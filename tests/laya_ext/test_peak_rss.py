"""Regression: a child's peak RSS is its own, not inherited from a large parent."""
from __future__ import annotations

import os
import subprocess
import sys

from .support import REPO_ROOT


def test_child_peak_rss_is_its_own_not_inherited_from_a_large_parent():
    ballast = b"x" * (300 * 1024 * 1024)  # written, so the pages are resident
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-c", "from laya_ext.cli import peak_rss_mib; print(peak_rss_mib())"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert len(ballast) > 0
    assert float(proc.stdout) < 250.0

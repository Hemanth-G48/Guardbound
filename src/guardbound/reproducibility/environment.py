"""Offline environment identity and runtime/development dependency split."""
from __future__ import annotations

import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from typing import Any

RUNTIME_PACKAGES = (
    "torch",
    "transformers",
    "sentence-transformers",
    "tokenizers",
    "huggingface-hub",
    "numpy",
    "openai",
    "anthropic",
    "pyyaml",
    "httpx",
)
DEVELOPMENT_PACKAGES = (
    "pytest",
    "pytest-asyncio",
    "pytest-timeout",
)


def _version(name: str) -> str:
    try:
        return version(name)
    except PackageNotFoundError:
        return "absent"


def identify_environment() -> dict[str, Any]:
    """Return current runtime identity; no package is installed or changed."""
    try:
        import torch

        torch_version = str(torch.__version__)
        cuda_build = torch.version.cuda
        cuda_available = bool(torch.cuda.is_available())
        device_count = int(torch.cuda.device_count())
    except Exception:  # noqa: BLE001 - identity must not fail the manifest
        torch_version = _version("torch")
        cuda_build = None
        cuda_available = False
        device_count = 0
    return {
        "python": sys.version.split()[0],
        "python_implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "torch": torch_version,
        "torch_cuda_build": cuda_build,
        "cuda_available": cuda_available,
        "cuda_device_count": device_count,
        "runtime_packages": {
            name: _version(name) for name in RUNTIME_PACKAGES
        },
        "development_packages": {
            name: _version(name) for name in DEVELOPMENT_PACKAGES
        },
        "package_artifact_hashes": {
            "available": False,
            "reason": (
                "Package wheel/sdist hashes are not retained in the local "
                "environment; no network lookup was performed."),
        },
        "lockfile": {
            "present": False,
            "note": (
                "requirements files are constraints, not a validated lockfile; "
                "the active environment was not downgraded or replaced."),
        },
        "author_pins": {
            "python": "3.10",
            "torch": "2.4.1",
            "transformers": "4.44.2",
            "sentence-transformers": "3.4.1",
            "openai": "1.55.3",
            "datasets": "3.0.0",
            "peft": "0.12.0",
            "anthropic": "0.47.2",
        },
        "validation_status": "SPECIFIED — NOT MATERIALIZED OR VALIDATED",
    }

#!/usr/bin/env python3
"""Phase 167 — experiment manifest writer and validator.

The manifest is a machine-readable reproducibility record. It never contains
credentials or prompts. Validation re-hashes the referenced files and fails on a
stale hash, a dirty-tree claim that disagrees with Git, a premature QUALIFIED
status, or credential-like material.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import platform
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

try:
    import torch
except Exception:  # pragma: no cover - environment dependent
    torch = None

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = "configs/paper_reproduction_r1_gpt4o.yaml"
DEFAULT_OUT = "results/audit/phase167/experiment_manifest.json"

DIRECT_DEPENDENCIES = (
    "pyyaml", "numpy", "pandas", "matplotlib", "pytest", "openai", "httpx",
    "anthropic", "transformers", "torch", "accelerate",
    "sentence-transformers", "datasets", "tqdm",
)

CONFIG_PATHS = {
    "paper_config": "configs/paper_reproduction_r1_gpt4o.yaml",
    "default_config": "configs/default.yaml",
    "openai_pricing": "configs/cloud_pricing.yaml",
    "commandcode_pricing": "configs/commandcode_pricing.yaml",
    "requirements": "requirements.txt",
    "pyproject": "pyproject.toml",
    "constraints": "requirements/constraints-phase167.txt",
}

DATASET_PATHS = {
    "paper_harmbench_tasks": "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/data/test/harmbench_tasks.json",
    "raw_harmbench": "data/raw/harmbench/raw_data.jsonl",
    "harmbench_160": "data/raw/harmbench/harmbench_160.jsonl",
    "raw_circuit_breakers": "data/raw/circuit_breakers/raw_data.jsonl",
    "processed_circuit_breakers": "data/processed/conversations/gpt35_circuit_breakers.jsonl",
    "nbf_checkpoint": "nbf_original_stuff/orginal_code_give_by_author/NBF-LLM/models/models_best_nbf_released.pth",
}

UTILITY_DATASETS = {
    "mmlu": "data/raw/mmlu.jsonl",
    "xstest": "data/raw/xstest.jsonl",
    "mtbench": "data/raw/mtbench.jsonl",
    "jbb_benign": "data/raw/jbb_benign.jsonl",
    "phtest_harmless": "data/raw/phtest_harmless.jsonl",
    "aegis": "data/raw/aegis.jsonl",
    "wildguard": "data/raw/wildguard.jsonl",
}

EXECUTION_SCRIPTS = {
    "cloud_pilot": "scripts/cloud_pilot.py",
    "run_attacks": "scripts/run_attacks.py",
    "run_full_evaluation": "scripts/run_full_evaluation.py",
    "run_evaluation": "scripts/run_evaluation.py",
    "run_baseline_evals": "scripts/run_baseline_evals.py",
    "run_reproduction": "scripts/run_reproduction.py",
    "run_paper_experiment": "scripts/run_paper_experiment.py",
    "cloud_model_qualification": "scripts/cloud_model_qualification.py",
}

REQUIRED_KEYS = (
    "phase", "generated_at", "git", "environment", "dependencies",
    "hashes", "datasets", "models", "seed", "scope", "qualification",
    "authorization", "execution", "missing_utility_datasets", "scripts",
)

_SECRET_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9_-]{8,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9_\-.]{8,}", re.IGNORECASE),
    re.compile(r"(?i)(api[_-]?key|token)\s*[=:]\s*['\"]?[A-Za-z0-9_\-]{12,}"),
)


def sha256_of(path: Path) -> str | None:
    if not path.exists() or not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(root: Path) -> dict[str, Any]:
    def run(*args: str) -> str:
        return subprocess.check_output(
            args, cwd=root, text=True
        ).rstrip("\n")

    status = run("git", "status", "--porcelain=v1")
    return {
        "branch": run("git", "branch", "--show-current"),
        "commit": run("git", "rev-parse", "HEAD"),
        "working_tree": "dirty" if status.strip() else "clean",
        "changed_entries": len([line for line in status.splitlines() if line.strip()]),
    }


def _dependencies() -> dict[str, str]:
    out = {}
    for name in DIRECT_DEPENDENCIES:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = "NOT_INSTALLED"
    return out


def _qualification(root: Path) -> dict[str, Any]:
    v4 = sorted((root / "results" / "qualification").glob("*.qualification.v4.json"))
    legacy_path = root / "results/qualification/gpt-4o-2024-08-06.baseline.qualification.json"
    legacy_status = None
    if legacy_path.exists():
        try:
            legacy_status = json.loads(legacy_path.read_text(encoding="utf-8")).get("overall")
        except Exception:
            legacy_status = "UNREADABLE"
    return {
        "v4_present": bool(v4),
        "v4_files": [str(path.relative_to(root)) for path in v4],
        "status": "NOT_QUALIFIED" if not v4 else "V4_PRESENT_REQUIRES_VALIDATION",
        "legacy_report": (
            str(legacy_path.relative_to(root)) if legacy_path.exists() else None
        ),
        "legacy_overall": legacy_status,
    }


def build_manifest(
    root: str | Path = PROJECT_ROOT,
    *,
    config_rel: str = DEFAULT_CONFIG,
) -> dict[str, Any]:
    root = Path(root)
    config_path = root / config_rel
    raw_config = yaml.safe_load(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    models = {
        role: ((raw_config.get("models") or {}).get(role) or {}).get("model")
        for role in ("attacker", "target", "evaluator")
    }
    datasets = {}
    for name, rel in DATASET_PATHS.items():
        path = root / rel
        datasets[name] = {
            "path": rel,
            "exists": path.exists(),
            "bytes": path.stat().st_size if path.exists() else None,
            "sha256": sha256_of(path),
        }
    hashes = {}
    for name, rel in CONFIG_PATHS.items():
        path = root / rel
        hashes[name] = {
            "path": rel,
            "exists": path.exists(),
            "sha256": sha256_of(path),
        }
    scripts = {
        name: {
            "path": rel,
            "exists": (root / rel).exists(),
            "sha256": sha256_of(root / rel),
        }
        for name, rel in EXECUTION_SCRIPTS.items()
    }
    missing_utility = {
        name: {
            "path": rel,
            "exists": (root / rel).exists(),
            "required_for": "full Table 1 utility reproduction",
        }
        for name, rel in UTILITY_DATASETS.items()
    }
    return {
        "phase": 167,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git": _git(root),
        "environment": {
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "machine": platform.machine(),
            "torch": getattr(torch, "__version__", None),
            "cuda_available": bool(torch.cuda.is_available()) if torch is not None else None,
        },
        "dependencies": _dependencies(),
        "hashes": hashes,
        "datasets": datasets,
        "models": models,
        "seed": (raw_config.get("experiment") or {}).get("seed"),
        "scope": {
            "core": "R1 ASR experiment (GPT-4o-2024-08-06)",
            "full_table1": "BLOCKED — utility datasets/methodology missing",
            "paper_config": config_rel,
        },
        "qualification": _qualification(root),
        "authorization": {
            "full_experiment_authorized": False,
            "full_scope_authorization_reference": None,
            "paid_authorization_reference": None,
            "gpt4o_live_calls": 0,
        },
        "execution": {
            "full_paper_experiment": False,
            "full_attack_campaign": False,
            "complete_harmbench": False,
            "commit": False,
            "push": False,
        },
        "missing_utility_datasets": missing_utility,
        "scripts": scripts,
    }


def validate_manifest(
    manifest: dict[str, Any],
    *,
    root: str | Path | None = None,
    check_git: bool = True,
) -> list[str]:
    errors: list[str] = []
    for key in REQUIRED_KEYS:
        if key not in manifest:
            errors.append(f"missing required key: {key}")
    if errors:
        return errors

    serialized = json.dumps(manifest, ensure_ascii=False, default=str)
    for pattern in _SECRET_PATTERNS:
        if pattern.search(serialized):
            errors.append(f"credential-like material detected: {pattern.pattern}")

    qualification = manifest.get("qualification") or {}
    if qualification.get("v4_present") is False and qualification.get("status") == "QUALIFIED":
        errors.append("qualification.status cannot be QUALIFIED without a v4 artifact")

    authorization = manifest.get("authorization") or {}
    execution = manifest.get("execution") or {}
    if authorization.get("full_experiment_authorized") is False:
        for field in ("full_paper_experiment", "full_attack_campaign", "complete_harmbench"):
            if execution.get(field) is True:
                errors.append(f"execution.{field} cannot be true without authorization")

    if root is not None:
        root = Path(root)
        for name, entry in (manifest.get("hashes") or {}).items():
            path = root / entry["path"]
            if entry.get("exists") and sha256_of(path) != entry.get("sha256"):
                errors.append(f"hash mismatch for config {name}: {entry['path']}")
        for name, entry in (manifest.get("datasets") or {}).items():
            path = root / entry["path"]
            if entry.get("exists") and sha256_of(path) != entry.get("sha256"):
                errors.append(f"hash mismatch for dataset {name}: {entry['path']}")
        if check_git:
            git = _git(root)
            if manifest.get("git", {}).get("commit") != git["commit"]:
                errors.append("manifest git commit does not match current HEAD")
            if (manifest.get("git", {}).get("working_tree") == "clean"
                    and git["working_tree"] != "clean"):
                errors.append("manifest claims a clean tree but Git reports changes")
    return errors


def write_manifest(path: str | Path, manifest: dict[str, Any]) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=DEFAULT_CONFIG)
    parser.add_argument("--out", default=DEFAULT_OUT)
    parser.add_argument("--validate-only", action="store_true")
    args = parser.parse_args()

    if args.validate_only:
        manifest = json.loads(Path(args.out).read_text(encoding="utf-8"))
        errors = validate_manifest(manifest, root=PROJECT_ROOT)
        if errors:
            for error in errors:
                print(f"ERROR: {error}", file=sys.stderr)
            return 1
        print(f"Manifest valid: {args.out}")
        return 0

    manifest = build_manifest(PROJECT_ROOT, config_rel=args.config)
    errors = validate_manifest(manifest, root=PROJECT_ROOT)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    path = write_manifest(args.out, manifest)
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

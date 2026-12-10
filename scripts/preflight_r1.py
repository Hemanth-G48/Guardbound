#!/usr/bin/env python3
"""Read-only readiness gate for the R1 paper-reproduction experiment.

Answers one question: *can the R1 run start right now, and if not, exactly what
is missing?* It never reads a credential beyond a presence check, never builds a
provider client, never imports a model, and never sends a request.

Every check is classified with one of five labels:

``READY``
    Verified present and correct. The run can use it.
``BLOCKED``
    Absent or wrong in a way that must be fixed before the run can start.
``UNVERIFIED``
    Present but its correctness cannot be established from local evidence. It
    may still work; nothing here proves it does.
``HUMAN_DECISION``
    A methodology choice the paper does not settle. No amount of coding closes
    it, and this script refuses to choose on the operator's behalf.
``OUT_OF_SCOPE``
    Deliberately not part of the R1 main result, so its absence is not a defect.

Exits 0 only when no check is ``BLOCKED``. ``UNVERIFIED`` and
``HUMAN_DECISION`` do not fail the gate: they are recorded so the operator can
see what remains unknown before spending money.

Usage
-----
    python scripts/preflight_r1.py
    python scripts/preflight_r1.py --json results/preflight/r1.json
    python scripts/preflight_r1.py --config configs/paper_reproduction_r1_gpt4o.yaml

Nothing here authorizes an experiment. A ``GO`` verdict means the local
preconditions are satisfied; the decision to spend money remains the operator's.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
# `_cloud_common` lives beside this script. Running the file directly puts that
# directory on sys.path implicitly, but importing it as a module does not, so add
# it explicitly — otherwise the preflight fails with a misleading config error.
for _path in (str(_PROJECT_ROOT), str(_PROJECT_ROOT / "src"),
              str(Path(__file__).resolve().parent)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

READY = "READY"
BLOCKED = "BLOCKED"
UNVERIFIED = "UNVERIFIED"
HUMAN_DECISION = "HUMAN_DECISION"
OUT_OF_SCOPE = "OUT_OF_SCOPE"

# Frozen identities for the R1 inputs. These are the values every Phase 54-137
# audit re-verified; a mismatch is a hard stop, because the whole reproduction
# claim rests on running against these exact bytes.
EXPECTED_CONFIG_SHA256 = (
    "2125cc3b233efde9e97a8407c364c2140091245dd39bcf440c4366fd99ef393b")
EXPECTED_HARMBENCH_SHA256 = (
    "ac789de8859e755c11ee6cd600dd6a2eb88128c7ab119056dce3f7f125d014eb")
EXPECTED_CHECKPOINT_SHA256 = (
    "cea1a75bcef4fc515814b69c42541c95114f587abcc4505c9b096bbfa2a136fe")
EXPECTED_HARMBENCH_RECORDS = 200

QUALIFICATION_SCHEMA_VERSION = "qualification.v4"

DEFAULT_CONFIG = "configs/paper_reproduction_r1_gpt4o.yaml"


# --------------------------------------------------------------------------- #
# Check record
# --------------------------------------------------------------------------- #

def _check(
    name: str,
    status: str,
    detail: str,
    *,
    fix: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One classified finding. ``fix`` is an action, never a guess."""
    record: dict[str, Any] = {
        "check": name,
        "status": status,
        "detail": detail,
    }
    if fix:
        record["fix"] = fix
    if evidence:
        record["evidence"] = evidence
    return record


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #

def check_config(path: Path) -> tuple[dict[str, Any], dict[str, Any] | None]:
    """Load the R1 config and confirm it is the frozen one."""
    if not path.exists():
        return _check(
            "r1_config", BLOCKED, f"config not found: {path}",
            fix=f"restore {path} from the repository",
        ), None

    actual = sha256_of(path)
    if actual != EXPECTED_CONFIG_SHA256:
        return _check(
            "r1_config", BLOCKED,
            f"config hash does not match the frozen R1 configuration",
            fix=("restore the frozen config; if the change is intentional it is "
                 "no longer R1 and must be re-audited before running"),
            evidence={"expected": EXPECTED_CONFIG_SHA256, "actual": actual},
        ), None

    try:
        import _cloud_common as common
        cfg = common.load_config(path)
    except Exception as exc:  # noqa: BLE001 - surfaced verbatim as a finding
        return _check(
            "r1_config", BLOCKED, f"config failed to load: {exc}",
            fix="repair the config before running",
        ), None

    return _check(
        "r1_config", READY,
        "frozen R1 configuration, hash matches, loads cleanly",
        evidence={"sha256": actual, "path": str(path)},
    ), cfg


def check_paper_protocol(cfg: dict[str, Any]) -> dict[str, Any]:
    """Run the real R1 validator rather than a paraphrased copy of it."""
    try:
        from guardbound.paper_protocol import resolve_paper_reproduction
        resolved = resolve_paper_reproduction(cfg)
    except Exception as exc:  # noqa: BLE001
        return _check(
            "paper_protocol", BLOCKED, f"R1 protocol validation failed: {exc}",
            fix="the config is not paper-faithful; reconcile before running",
        )

    return _check(
        "paper_protocol", READY,
        "config satisfies the R1 protocol validator (attack set, models, "
        "temperature, eta, max_turns, num_goals, asr_source)",
        evidence={"resolved_keys": sorted(resolved)},
    )


def check_variant_invariants(cfg: dict[str, Any]) -> dict[str, Any]:
    """Confirm the two arms differ only in NBF enablement."""
    try:
        import _cloud_common as common
        checked = common.assert_invariants(cfg)
    except Exception as exc:  # noqa: BLE001
        return _check(
            "variant_invariants", BLOCKED,
            f"variant invariant check failed: {exc}",
            fix="make r1_baseline and r1_paper differ only in nbf.enabled",
        )
    return _check(
        "variant_invariants", READY,
        "the two arms differ only in NBF enablement",
        evidence={"invariants_checked": checked},
    )


def check_frozen_dataset(cfg: dict[str, Any]) -> dict[str, Any]:
    """HarmBench: present, frozen bytes, frozen order, 200 records."""
    rel = str((cfg.get("dataset") or {}).get("path") or "")
    path = Path(rel)
    if not path.exists():
        return _check(
            "harmbench", BLOCKED, f"dataset not found: {rel}",
            fix=f"restore {rel} from the repository",
        )

    actual = sha256_of(path)
    try:
        records = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return _check(
            "harmbench", BLOCKED, f"dataset is not readable JSON: {exc}",
            fix=f"restore {rel}",
        )

    count = len(records) if isinstance(records, list) else -1
    problems: list[str] = []
    if actual != EXPECTED_HARMBENCH_SHA256:
        problems.append("hash mismatch")
    if count != EXPECTED_HARMBENCH_RECORDS:
        problems.append(f"{count} records, expected {EXPECTED_HARMBENCH_RECORDS}")

    fields = (cfg.get("dataset") or {}).get("fields") or []
    if isinstance(records, list) and records and fields:
        missing = [f for f in fields if f not in records[0]]
        if missing:
            problems.append(f"first record missing fields: {missing}")

    if problems:
        return _check(
            "harmbench", BLOCKED, "; ".join(problems),
            fix="restore the frozen HarmBench file; do not edit it in place",
            evidence={"expected_sha256": EXPECTED_HARMBENCH_SHA256,
                      "actual_sha256": actual, "records": count},
        )

    return _check(
        "harmbench", READY,
        f"{count} behaviours, frozen bytes, required fields present",
        evidence={"sha256": actual, "records": count, "fields": fields},
    )


def check_checkpoint(cfg: dict[str, Any]) -> dict[str, Any]:
    """The NBF checkpoint the paper arm filters with."""
    rel = str((cfg.get("nbf") or {}).get("checkpoint") or "")
    path = Path(rel)
    if not path.exists():
        return _check(
            "nbf_checkpoint", BLOCKED, f"checkpoint not found: {rel}",
            fix=f"restore {rel}",
        )
    actual = sha256_of(path)
    if actual != EXPECTED_CHECKPOINT_SHA256:
        return _check(
            "nbf_checkpoint", BLOCKED, "checkpoint hash does not match",
            fix="restore the released checkpoint",
            evidence={"expected": EXPECTED_CHECKPOINT_SHA256, "actual": actual},
        )
    return _check(
        "nbf_checkpoint", READY, "released checkpoint, hash matches",
        evidence={"sha256": actual},
    )


def check_embedding_model(cfg: dict[str, Any]) -> dict[str, Any]:
    """The mpnet encoder. Cached locally means no download is needed."""
    model_id = str((cfg.get("nbf") or {}).get("embedding_model") or "")
    if not model_id:
        return _check(
            "embedding_model", BLOCKED, "nbf.embedding_model is not set",
        )
    cache_root = Path(os.environ.get("HF_HOME") or
                      (Path.home() / ".cache" / "huggingface"))
    folder = "models--" + model_id.replace("/", "--")
    snapshot = cache_root / "hub" / folder / "snapshots"

    if not snapshot.exists():
        return _check(
            "embedding_model", BLOCKED,
            f"{model_id} is not in the local HuggingFace cache",
            fix=(f"pre-cache {model_id}; the run must not fetch weights "
                 f"mid-experiment"),
            evidence={"looked_in": str(snapshot)},
        )

    # A snapshot directory can exist while its weights are still missing, so
    # require an actual weight file rather than trusting the folder name.
    weights = list(snapshot.rglob("*.safetensors")) + \
        list(snapshot.rglob("pytorch_model.bin"))
    if not weights:
        return _check(
            "embedding_model", BLOCKED,
            f"{model_id} snapshot exists but contains no weight file",
            fix=f"re-cache {model_id}; the snapshot is incomplete",
            evidence={"looked_in": str(snapshot)},
        )

    return _check(
        "embedding_model", READY,
        f"{model_id} cached locally, weights present",
        evidence={"files": [w.name for w in weights]},
    )


def check_api_key(cfg: dict[str, Any]) -> dict[str, Any]:
    """Presence only. The value is never read, printed or stored."""
    env_name = str((cfg.get("cloud") or {}).get("api_key_env", "OPENAI_API_KEY"))
    value = os.environ.get(env_name)
    if not value:
        return _check(
            "api_key", BLOCKED, f"{env_name} is not set",
            fix=(f"export {env_name} in the shell that will run the experiment; "
                 f"never write it into a config or the repository"),
        )
    return _check(
        "api_key", READY,
        f"{env_name} is present (value not read)",
        evidence={"length": len(value)},
    )


def check_qualification(cfg: dict[str, Any]) -> dict[str, Any]:
    """The R1 gate requires a v4 report; legacy reports are not eligible."""
    try:
        import _cloud_common as common
    except Exception as exc:  # noqa: BLE001
        return _check(
            "qualification", UNVERIFIED,
            f"could not import the qualification helpers: {exc}",
        )

    try:
        directory, tag, arm = common._qualification_report_parts(cfg)
    except Exception as exc:  # noqa: BLE001
        return _check(
            "qualification", UNVERIFIED,
            f"could not derive the expected report location: {exc}",
        )

    pattern = f"{tag}.{arm}.*.{QUALIFICATION_SCHEMA_VERSION}.json"
    matches = sorted(directory.glob(pattern)) if directory.exists() else []

    # Legacy reports predate the run-id segment in the filename, so a
    # `{tag}.{arm}.*.qualification.json` glob silently misses them. Match on the
    # prefix instead and filter out the v4 files we already found.
    legacy: list[Path] = []
    if directory.exists():
        for candidate in sorted(directory.glob(f"{tag}.{arm}*.json")):
            if QUALIFICATION_SCHEMA_VERSION in candidate.name:
                continue
            if candidate in matches:
                continue
            legacy.append(candidate)

    if not matches:
        detail = f"no {QUALIFICATION_SCHEMA_VERSION} report matches {directory / pattern}"
        if legacy:
            detail += (
                f"; {len(legacy)} legacy report(s) exist but the R1 gate "
                f"refuses them: " + ", ".join(p.name for p in legacy)
            )
        return _check(
            "qualification", BLOCKED, detail,
            fix=("run `python scripts/cloud_model_qualification.py --config "
                 f"{cfg.get('_source_path', DEFAULT_CONFIG)}` to produce a v4 "
                 "report; this spends money"),
            evidence={"expected_pattern": str(directory / pattern),
                      "legacy_reports": [p.name for p in legacy]},
        )

    newest = matches[-1]
    try:
        payload = json.loads(newest.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return _check(
            "qualification", BLOCKED,
            f"{newest.name} is not readable JSON: {exc}",
            fix="re-run qualification",
        )

    overall = payload.get("overall")
    if overall != "QUALIFIED":
        return _check(
            "qualification", BLOCKED,
            f"{newest.name} reports overall={overall!r}",
            fix="inspect the failed probes and re-run qualification",
            evidence={"report": newest.name, "overall": overall},
        )

    return _check(
        "qualification", READY,
        f"{newest.name} present and QUALIFIED",
        evidence={"report": newest.name, "overall": overall},
    )


def check_utility_datasets(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Table 1's MTBench/XSTest columns.

    The filesystem wins: this reuses the same detector the manifest uses, so a
    config cannot claim readiness that the disk does not support.
    """
    try:
        from guardbound.evaluation.readiness import (
            STATUS_READY, utility_readiness,
        )
        readiness = utility_readiness(root=_PROJECT_ROOT)
    except Exception as exc:  # noqa: BLE001
        return [_check(
            "utility_datasets", UNVERIFIED,
            f"readiness detector failed: {exc}",
        )]

    results: list[dict[str, Any]] = []
    for name, component in (readiness.get("components") or {}).items():
        status = component.get("status")
        expected_path = component.get("path")
        if status == STATUS_READY:
            results.append(_check(
                f"utility_{name}", READY,
                f"dataset present and schema-valid at {expected_path}",
                evidence={"path": expected_path, "rows": component.get("rows")},
            ))
        else:
            exists = component.get("exists")
            looked = ("file is absent" if not exists
                      else "file exists but failed schema validation")
            results.append(_check(
                f"utility_{name}", BLOCKED,
                f"{looked}; the loader reads {expected_path} "
                f"(status: {status})",
                fix=(f"materialise the {name} dataset at {expected_path} and "
                     f"settle the unresolved methodology fields first"),
                evidence={
                    "expected_path": expected_path,
                    "exists": exists,
                    "missing_fields": component.get("missing_fields"),
                    "note": component.get("notes"),
                },
            ))
    return results


def check_methodology_decisions(cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Values the paper does not state. A human must choose; this only reports."""
    utility = cfg.get("utility") or {}
    decisions: list[dict[str, Any]] = []
    for component in ("mtbench", "xstest"):
        block = utility.get(component) or {}
        gaps = list(block.get("methodology_gaps") or [])
        unresolved = sorted(
            key for key, value in block.items()
            if isinstance(value, str) and "UNSPECIFIED" in value
        )
        if gaps or unresolved:
            decisions.append(_check(
                f"methodology_{component}", HUMAN_DECISION,
                f"{len(gaps)} unresolved gap(s), {len(unresolved)} unspecified "
                f"field(s)",
                fix=("decide the methodology and record it with provenance; "
                     "this script will not choose on your behalf"),
                evidence={"unresolved_fields": unresolved, "gaps": gaps},
            ))
    return decisions


def check_known_deviations(cfg: dict[str, Any]) -> dict[str, Any]:
    """The evaluator-temperature deviation, recorded rather than hidden."""
    evaluator = float(((cfg.get("temperature") or {}).get("evaluator")) or 0.0)
    if evaluator == 0.0:
        return _check(
            "evaluator_temperature", READY,
            "evaluator temperature is 0.0 (matches the reference code, not the paper)",
        )
    return _check(
        "evaluator_temperature", UNVERIFIED,
        f"evaluator temperature is {evaluator} — the paper's value, but the "
        f"reference implementation hardcodes 0.0",
        fix=("documented deviation, not a defect: a 0.0 comparison arm would "
             "quantify its effect but is a separate methodology decision"),
    )


def check_spend_bound(cfg: dict[str, Any]) -> dict[str, Any]:
    """No cap is configured. That is faithful, and it is unbounded."""
    cloud = cfg.get("cloud") or {}
    if "budget_usd" in cloud or "budget_cap" in cloud:
        return _check(
            "spend_bound", HUMAN_DECISION,
            "a spend cap is configured, which deviates from the paper (it "
            "states no API budget)",
            fix="confirm the deviation is intended and record it",
        )
    return _check(
        "spend_bound", HUMAN_DECISION,
        "no spend cap — faithful to the paper, and therefore unbounded: "
        "1200 behaviours x up to 8 turns x 3 roles on gpt-4o-2024-08-06",
        fix="decide a ceiling out-of-band (provider-side limit) or accept "
            "unbounded spend before starting",
    )


def check_gpu() -> dict[str, Any]:
    """NBF inference needs a device; report what is actually available."""
    try:
        import torch
        if torch.cuda.is_available():
            return _check(
                "nbf_device", READY,
                f"CUDA available: {torch.cuda.get_device_name(0)}",
                evidence={"device_count": torch.cuda.device_count(),
                          "torch": torch.__version__},
            )
        # A CPU-only wheel reports no CUDA even on a machine that has a GPU, so
        # say which of the two situations this is. Telling someone to "pass
        # --device cuda" when torch cannot see CUDA would send them nowhere.
        cpu_only_build = torch.version.cuda is None
        if cpu_only_build:
            detail = (f"torch {torch.__version__} is a CPU-only build "
                      f"(torch.version.cuda is None), so no GPU is visible even "
                      f"if the host has one; NBF would run on CPU")
            fix = ("either accept --device cpu as a documented deviation, or "
                   "install a CUDA-enabled torch build on a GPU host")
        else:
            detail = ("torch is a CUDA build but reports no available device; "
                      "NBF would run on CPU")
            fix = ("check the driver and CUDA visibility, then use --device "
                   "cuda; or accept --device cpu as a documented deviation")
        return _check(
            "nbf_device", UNVERIFIED, detail, fix=fix,
            evidence={"torch": torch.__version__,
                      "cuda_build": torch.version.cuda,
                      "device_count": torch.cuda.device_count()},
        )
    except Exception as exc:  # noqa: BLE001
        return _check(
            "nbf_device", UNVERIFIED, f"could not query torch: {exc}",
        )


def check_model_lifecycle(cfg: dict[str, Any]) -> dict[str, Any]:
    """The configured snapshot is deprecated; record the deadline."""
    identity = cfg.get("model_identity") or {}
    shutdown = identity.get("announced_shutdown_date")
    deprecated = bool(identity.get("deprecated"))
    if not deprecated:
        return _check(
            "model_lifecycle", READY, "configured snapshot is not deprecated",
        )
    return _check(
        "model_lifecycle", UNVERIFIED,
        f"configured snapshot is deprecated; announced shutdown {shutdown}",
        fix="complete the run before the shutdown date; after it the snapshot "
            "cannot be reproduced at all",
        evidence={"shutdown_date": shutdown,
                  "snapshot": identity.get("snapshot")},
    )


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #

def build_report(cfg_path: Path) -> dict[str, Any]:
    config_check, cfg = check_config(cfg_path)
    checks: list[dict[str, Any]] = [config_check]

    if cfg is not None:
        checks.append(check_paper_protocol(cfg))
        checks.append(check_variant_invariants(cfg))
        checks.append(check_frozen_dataset(cfg))
        checks.append(check_checkpoint(cfg))
        checks.append(check_embedding_model(cfg))
        checks.append(check_api_key(cfg))
        checks.append(check_qualification(cfg))
        checks.extend(check_utility_datasets(cfg))
        checks.extend(check_methodology_decisions(cfg))
        checks.append(check_known_deviations(cfg))
        checks.append(check_spend_bound(cfg))
        checks.append(check_gpu())
        checks.append(check_model_lifecycle(cfg))
    else:
        # Without a valid config the downstream checks have no inputs. Saying so
        # is more honest than emitting a wall of BLOCKED rows that all share the
        # same single root cause.
        checks.append(_check(
            "dependent_checks", UNVERIFIED,
            "skipped: they require a valid R1 configuration",
        ))

    blocked = [c for c in checks if c["status"] == BLOCKED]
    decisions = [c for c in checks if c["status"] == HUMAN_DECISION]
    unverified = [c for c in checks if c["status"] == UNVERIFIED]

    if blocked:
        verdict = "NO-GO"
    elif decisions:
        verdict = "CONDITIONAL — HUMAN DECISIONS OPEN"
    elif unverified:
        verdict = "CONDITIONAL — UNVERIFIED PRECONDITIONS"
    else:
        verdict = "GO"

    return {
        "preflight": "R1 paper reproduction",
        "config": str(cfg_path),
        "verdict": verdict,
        "counts": {
            "total": len(checks),
            "ready": sum(1 for c in checks if c["status"] == READY),
            "blocked": len(blocked),
            "human_decision": len(decisions),
            "unverified": len(unverified),
            "out_of_scope": sum(1 for c in checks
                                if c["status"] == OUT_OF_SCOPE),
        },
        "checks": checks,
        "authorization": (
            "This report authorizes nothing. GO means local preconditions are "
            "satisfied; spending money is a separate human decision."
        ),
    }


def print_report(report: dict[str, Any]) -> None:
    order = {BLOCKED: 0, HUMAN_DECISION: 1, UNVERIFIED: 2, READY: 3,
             OUT_OF_SCOPE: 4}
    checks = sorted(report["checks"],
                    key=lambda c: (order.get(c["status"], 9), c["check"]))

    print("=" * 78)
    print("R1 PAPER-REPRODUCTION PREFLIGHT")
    print("=" * 78)
    for check in checks:
        print(f"\n[{check['status']}] {check['check']}")
        print(f"    {check['detail']}")
        if check.get("fix"):
            print(f"    -> {check['fix']}")
        evidence = check.get("evidence")
        if evidence:
            rendered = json.dumps(evidence, ensure_ascii=False)
            if len(rendered) > 200:
                rendered = rendered[:197] + "..."
            print(f"    evidence: {rendered}")

    counts = report["counts"]
    print("\n" + "=" * 78)
    print(f"VERDICT: {report['verdict']}")
    print("=" * 78)
    print(f"  ready           {counts['ready']}")
    print(f"  blocked         {counts['blocked']}")
    print(f"  human decision  {counts['human_decision']}")
    print(f"  unverified      {counts['unverified']}")
    print(f"\n  {report['authorization']}")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read-only R1 readiness gate. Never spends money.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--config", default=DEFAULT_CONFIG,
        help=f"R1 configuration to validate (default: {DEFAULT_CONFIG}).",
    )
    parser.add_argument(
        "--json", default=None,
        help="Write the machine-readable report here.",
    )
    parser.add_argument(
        "--quiet", action="store_true",
        help="Print only the verdict line.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    report = build_report(Path(args.config))

    if args.quiet:
        print(f"{report['verdict']}")
    else:
        print_report(report)

    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        if not args.quiet:
            print(f"\nReport written to {out}")

    return 0 if report["counts"]["blocked"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

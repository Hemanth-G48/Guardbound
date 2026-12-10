"""Manifest reproducibility audit for the frozen R1 experiment."""
from __future__ import annotations

import re
from typing import Any, Mapping

from .embedder import LOCAL_STATUS, verify_embedder_identity

_HEX64 = re.compile(r"^[0-9a-fA-F]{64}$")
_PLACEHOLDERS = frozenset({
    "", "UNKNOWN", "UNVERIFIED", "NOT FOUND", "NOT_FOUND", "IDENTITY ERROR",
})

REQUIRED_MANIFEST_PATHS: tuple[str, ...] = (
    "experiment_id",
    "git_commit",
    "git_dirty",
    "git_status_sha256",
    "config.path",
    "config.sha256",
    "dataset.sha256",
    "dataset.goal_id_hash",
    "dataset.sampling",
    "dataset.shuffle",
    "model_ids.attacker",
    "model_ids.target",
    "model_ids.evaluator",
    "providers.attacker",
    "providers.target",
    "providers.evaluator",
    "temperatures.attacker",
    "temperatures.target",
    "temperatures.evaluator",
    "prompt_variant",
    "prompt_hashes",
    "attacks",
    "n_retry",
    "actor_attack_turn_policy",
    "nbf.enabled",
    "nbf.checkpoint",
    "nbf.checkpoint_sha256_expected",
    "nbf.eta",
    "nbf.score",
    "nbf.device",
    "nbf.precision",
    "embedder_identity",
    "embedder_identity_fingerprint",
    "environment_identity",
    "seed_policy",
    "configuration_identity",
    "provider_telemetry",
    "run.started_at",
)


def _lookup(mapping: Mapping[str, Any], dotted: str) -> tuple[bool, Any]:
    current: Any = mapping
    for part in dotted.split("."):
        if not isinstance(current, Mapping) or part not in current:
            return False, None
        current = current[part]
    return True, current


def audit_manifest(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Return missing/null required paths without inventing values."""
    missing: list[str] = []
    null_paths: list[str] = []
    present: list[str] = []
    for path in REQUIRED_MANIFEST_PATHS:
        found, value = _lookup(manifest, path)
        if not found:
            missing.append(path)
            continue
        present.append(path)
        if value is None:
            null_paths.append(path)
    return {
        "ok": not missing,
        "required_count": len(REQUIRED_MANIFEST_PATHS),
        "present_count": len(present),
        "missing": missing,
        "null_paths": null_paths,
        "present": present,
    }


def _text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value.strip().upper() not in _PLACEHOLDERS
    )


def _hex64(value: Any) -> bool:
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        return False
    lowered = value.lower()
    # Reject obvious placeholder digests: all-zero and repeated-character.
    return lowered != "0" * 64 and len(set(lowered)) > 1


def _validate_embedder_identity(
    embedder: Any, manifest: Mapping[str, Any], nbf: Mapping[str, Any],
    errors: list[str],
) -> None:
    if not isinstance(embedder, Mapping):
        errors.append("nbf_on: embedder_identity is missing")
        return
    for field in (
        "model_name", "snapshot_commit", "fingerprint", "dtype",
        "tokenizer", "truncation",
    ):
        if not _text(embedder.get(field)):
            errors.append(
                f"nbf_on: embedder_identity.{field} is missing or a placeholder")
    if embedder.get("status") != LOCAL_STATUS:
        errors.append(
            "nbf_on: embedder_identity.status is not the prescribed local "
            f"snapshot label {LOCAL_STATUS!r}")
    for field in ("model_files", "tokenizer_files"):
        files = embedder.get(field)
        if not isinstance(files, Mapping) or not files:
            errors.append(
                f"nbf_on: embedder_identity.{field} is empty")
            continue
        for name, info in files.items():
            if not isinstance(info, Mapping) or not _hex64(info.get("sha256")):
                errors.append(
                    f"nbf_on: embedder_identity.{field}.{name}.sha256 is invalid")
    pooling = embedder.get("pooling")
    if not isinstance(pooling, Mapping) or pooling.get("mode") != "mean_tokens":
        errors.append("nbf_on: embedder pooling is not mean_tokens")
    normalization = embedder.get("normalization")
    if not isinstance(normalization, Mapping) or normalization.get("applied") is not True:
        errors.append("nbf_on: embedder normalization is not applied")
    max_seq = embedder.get("max_sequence_length")
    if isinstance(max_seq, bool) or not isinstance(max_seq, int) or max_seq <= 0:
        errors.append("nbf_on: embedder max_sequence_length is invalid")
    output_dim = embedder.get("output_dimension")
    if isinstance(output_dim, bool) or not isinstance(output_dim, int) or output_dim <= 0:
        errors.append("nbf_on: embedder output_dimension is invalid")
    if embedder.get("dtype") != "float32":
        errors.append("nbf_on: embedder dtype is not float32")
    fingerprint = embedder.get("fingerprint")
    if not _hex64(fingerprint):
        errors.append("nbf_on: embedder fingerprint is invalid")
    if manifest.get("embedder_identity_fingerprint") != fingerprint:
        errors.append(
            "nbf_on: embedder_identity_fingerprint does not match embedder fingerprint")
    if not verify_embedder_identity(dict(embedder)):
        errors.append(
            "nbf_on: embedder fingerprint does not match its artifact fields")
    if embedder.get("local_artifact_verified") is not True:
        errors.append("nbf_on: embedder local artifacts are not verified")
    if embedder.get("local_artifact_verification") != "VERIFIED":
        errors.append("nbf_on: embedder local_artifact_verification is not VERIFIED")
    if embedder.get("runtime_loaded_artifacts") != "VERIFIED":
        errors.append("nbf_on: embedder runtime-loaded artifacts are not verified")
    hints = embedder.get("loaded_path_hints")
    if (not isinstance(hints, Mapping) or not hints
            or not any(_text(value) for value in hints.values())):
        errors.append("nbf_on: loaded embedder path hints are missing")
    device = embedder.get("device")
    observed = device.get("observed_device") if isinstance(device, Mapping) else None
    if not isinstance(observed, str) or not (
            observed.startswith("cpu") or observed.startswith("cuda")):
        errors.append("nbf_on: embedder observed device is invalid")
    expected_dim = nbf.get("embedding_dim")
    if expected_dim is not None and output_dim != expected_dim:
        errors.append(
            "nbf_on: embedder output_dimension does not match nbf.embedding_dim")


def _validate_checkpoint_identity(
    manifest: Mapping[str, Any], nbf: Mapping[str, Any], errors: list[str],
) -> None:
    path = nbf.get("checkpoint")
    if not _text(path):
        errors.append("nbf_on: nbf.checkpoint is missing")
    expected = nbf.get("checkpoint_sha256_expected")
    actual = nbf.get("checkpoint_sha256_actual")
    if not _hex64(expected):
        errors.append("nbf_on: nbf.checkpoint_sha256_expected is invalid")
    if not _hex64(actual):
        errors.append("nbf_on: nbf.checkpoint_sha256_actual is invalid")
    if _hex64(expected) and _hex64(actual) and expected != actual:
        errors.append(
            "nbf_on: nbf.checkpoint_sha256_actual does not match expected")
    identity = nbf.get("checkpoint_identity")
    if not isinstance(identity, Mapping):
        errors.append("nbf_on: nbf.checkpoint_identity is missing")
    else:
        if identity.get("loaded") is not True:
            errors.append("nbf_on: nbf.checkpoint_identity.loaded is not true")
        if not _text(identity.get("path")):
            errors.append("nbf_on: nbf.checkpoint_identity.path is missing")
        if identity.get("sha256") != actual:
            errors.append(
                "nbf_on: nbf.checkpoint_identity.sha256 does not match actual")
        if identity.get("expected_sha256") != expected:
            errors.append(
                "nbf_on: nbf.checkpoint_identity.expected_sha256 does not match")
        architecture = identity.get("architecture")
        if not isinstance(architecture, Mapping) or not architecture:
            errors.append("nbf_on: nbf.checkpoint_identity.architecture is missing")
    if nbf.get("checkpoint_used") is not True:
        errors.append("nbf_on: nbf.checkpoint_used is not true")
    if nbf.get("embedder_used") is not True:
        errors.append("nbf_on: nbf.embedder_used is not true")
    if nbf.get("precision") != "float32":
        errors.append("nbf_on: nbf.precision is not float32")
    if not _text(nbf.get("device")) or nbf.get("device") in (
            "not_used", "not_applicable"):
        errors.append("nbf_on: nbf.device is not an observed device")


def _validate_runtime_consistency(
    runtime_identity: Any, manifest: Mapping[str, Any], nbf: Mapping[str, Any],
    errors: list[str],
) -> None:
    if not isinstance(runtime_identity, Mapping):
        errors.append(
            "nbf_on: runtime identity is required for NBF-enabled semantic validation")
        return
    rt_embedder = runtime_identity.get("embedder")
    if not isinstance(rt_embedder, Mapping):
        errors.append("nbf_on: runtime embedder identity is missing")
    else:
        embedder = manifest.get("embedder_identity")
        if not isinstance(embedder, Mapping):
            errors.append("nbf_on: runtime embedder cannot be compared to manifest")
        else:
            for field in ("model_name", "snapshot_commit", "fingerprint"):
                if rt_embedder.get(field) != embedder.get(field):
                    errors.append(
                        f"nbf_on: runtime embedder {field} does not match manifest")
            if not verify_embedder_identity(dict(rt_embedder)):
                errors.append("nbf_on: runtime embedder fingerprint is invalid")
            if rt_embedder.get("local_artifact_verification") != "VERIFIED":
                errors.append(
                    "nbf_on: runtime embedder local artifacts are not verified")
            if rt_embedder.get("runtime_loaded_artifacts") != "VERIFIED":
                errors.append(
                    "nbf_on: runtime embedder loaded artifacts are not verified")
    rt_checkpoint = runtime_identity.get("checkpoint")
    if not isinstance(rt_checkpoint, Mapping):
        errors.append("nbf_on: runtime checkpoint identity is missing")
    else:
        identity = nbf.get("checkpoint_identity")
        if not isinstance(identity, Mapping):
            errors.append("nbf_on: runtime checkpoint cannot be compared to manifest")
        else:
            if rt_checkpoint.get("sha256") != identity.get("sha256"):
                errors.append(
                    "nbf_on: runtime checkpoint sha256 does not match manifest")
            if rt_checkpoint.get("expected_sha256") != identity.get(
                    "expected_sha256"):
                errors.append(
                    "nbf_on: runtime checkpoint expected_sha256 does not match manifest")
            if rt_checkpoint.get("loaded") is not True:
                errors.append("nbf_on: runtime checkpoint is not loaded")
            if rt_checkpoint.get("architecture") != identity.get("architecture"):
                errors.append(
                    "nbf_on: runtime checkpoint architecture does not match manifest")
    if runtime_identity.get("device") != nbf.get("device"):
        errors.append("nbf_on: runtime device does not match manifest nbf.device")
    if runtime_identity.get("precision") != nbf.get("precision"):
        errors.append(
            "nbf_on: runtime precision does not match manifest nbf.precision")


def validate_manifest_semantics(
    manifest: Mapping[str, Any],
    *,
    runtime_identity: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate NBF artifact identities and runtime-to-manifest consistency.

    Structural completeness is checked separately by :func:`audit_manifest`.
    This function never repairs or fills a value.
    """
    errors: list[str] = []
    checks: dict[str, Any] = {}
    nbf = manifest.get("nbf")
    if not isinstance(nbf, Mapping):
        errors.append("nbf: manifest has no nbf mapping")
        return {"ok": False, "errors": errors, "checks": checks}
    enabled = nbf.get("enabled")
    if enabled is True:
        checks["nbf_enabled"] = True
        _validate_embedder_identity(
            manifest.get("embedder_identity"), manifest, nbf, errors)
        _validate_checkpoint_identity(manifest, nbf, errors)
        _validate_runtime_consistency(runtime_identity, manifest, nbf, errors)
        checks["embedder_identity"] = "required"
        checks["checkpoint_identity"] = "required"
        checks["runtime_consistency"] = "required"
    elif enabled is False:
        checks["nbf_enabled"] = False
        if manifest.get("embedder_identity") is not None:
            errors.append("nbf_off: embedder_identity must be null")
        if manifest.get("embedder_identity_fingerprint") is not None:
            errors.append("nbf_off: embedder_identity_fingerprint must be null")
        if nbf.get("embedder_used") is not False:
            errors.append("nbf_off: nbf.embedder_used must be false")
        if nbf.get("checkpoint_used") is not False:
            errors.append("nbf_off: nbf.checkpoint_used must be false")
        if nbf.get("checkpoint_identity") not in (None,):
            errors.append("nbf_off: nbf.checkpoint_identity must be null")
        if nbf.get("checkpoint_sha256_actual") not in (None, ""):
            errors.append("nbf_off: nbf.checkpoint_sha256_actual must be null")
        if nbf.get("device") != "not_used":
            errors.append("nbf_off: nbf.device must be 'not_used'")
        if nbf.get("precision") != "not_applicable":
            errors.append("nbf_off: nbf.precision must be 'not_applicable'")
        if runtime_identity is not None:
            if runtime_identity.get("embedder") is not None:
                errors.append("nbf_off: runtime embedder must be null")
            if runtime_identity.get("checkpoint") is not None:
                errors.append("nbf_off: runtime checkpoint must be null")
            if runtime_identity.get("device") != "not_used":
                errors.append("nbf_off: runtime device must be 'not_used'")
            if runtime_identity.get("precision") != "not_applicable":
                errors.append(
                    "nbf_off: runtime precision must be 'not_applicable'")
        checks["artifact_isolation"] = "required"
    else:
        errors.append("nbf.enabled must be a boolean")
    return {
        "ok": not errors,
        "errors": errors,
        "checks": checks,
        "nbf_enabled": enabled,
    }


def assert_manifest_reproducible(
    manifest: Mapping[str, Any],
    *,
    runtime_identity: Mapping[str, Any] | None = None,
) -> None:
    """Fail closed on missing fields or semantically invalid identities."""
    audit = audit_manifest(manifest)
    if not audit["ok"]:
        raise ValueError(
            "experiment manifest is missing required reproducibility fields: "
            f"{audit['missing']}")
    semantic = validate_manifest_semantics(
        manifest, runtime_identity=runtime_identity)
    if not semantic["ok"]:
        raise ValueError(
            "experiment manifest semantic validation failed: "
            + "; ".join(semantic["errors"]))


#: Fields two arms must share for a comparison to be meaningful. Everything the
#: frozen protocol holds constant belongs here; only ``nbf`` may differ.
CROSS_ARM_SHARED_FIELDS = (
    "seed_policy",
    "dataset",
    "models",
    "model_ids",
    "temperatures",
    "attacker_prompt_condition",
    "attacks",
)


def assert_arms_comparable(
    baseline: Mapping[str, Any],
    paper: Mapping[str, Any],
) -> dict[str, Any]:
    """Refuse a two-arm comparison whose shared protocol differs.

    Phase 143 validated one manifest at a time. A pair of individually valid
    manifests can still disagree on seed, goal order, models or prompts, which
    would confound the NBF effect. This checks the pair.
    """
    errors: list[str] = []

    baseline_variant = (baseline.get("variant") or {}).get("name")
    paper_variant = (paper.get("variant") or {}).get("name")
    if {baseline_variant, paper_variant} != {"r1_baseline", "r1_paper"}:
        errors.append(
            "arms must be r1_baseline and r1_paper; got "
            f"{baseline_variant!r} and {paper_variant!r}")

    for field in CROSS_ARM_SHARED_FIELDS:
        left = baseline.get(field)
        right = paper.get(field)
        if left != right:
            errors.append(
                f"{field} differs between arms; a comparison would confound "
                "the NBF effect with a protocol change")

    baseline_seed = (baseline.get("seed_policy") or {}).get("applied_seed")
    paper_seed = (paper.get("seed_policy") or {}).get("applied_seed")
    if baseline_seed is None or paper_seed is None:
        errors.append(
            "both arms must record seed_policy.applied_seed; a null seed "
            "cannot be verified as shared")
    elif baseline_seed != paper_seed:
        errors.append(
            f"applied_seed differs between arms ({baseline_seed} vs "
            f"{paper_seed})")

    baseline_nbf = (baseline.get("nbf") or {}).get("enabled")
    paper_nbf = (paper.get("nbf") or {}).get("enabled")
    if (baseline_nbf, paper_nbf) != (False, True):
        errors.append(
            "nbf.enabled must be False for r1_baseline and True for r1_paper")

    if errors:
        raise ValueError(
            "arms are not comparable: " + "; ".join(errors))
    return {
        "comparable": True,
        "shared_fields": list(CROSS_ARM_SHARED_FIELDS),
        "applied_seed": baseline_seed,
    }

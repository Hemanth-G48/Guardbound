"""Phase 167 — experiment manifest validation tests (offline)."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
for path in (ROOT, ROOT / "src", SCRIPTS):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import phase167_experiment_manifest as manifest_mod  # noqa: PLC0415


def _manifest() -> dict:
    return manifest_mod.build_manifest(ROOT)


def test_generated_manifest_is_valid():
    manifest = _manifest()
    assert manifest_mod.validate_manifest(manifest, root=ROOT) == []
    assert manifest["phase"] == 167
    assert manifest["qualification"]["v4_present"] is False
    assert manifest["authorization"]["full_experiment_authorized"] is False
    assert manifest["execution"]["full_paper_experiment"] is False


def test_manifest_detects_config_hash_mismatch():
    manifest = _manifest()
    manifest["hashes"]["paper_config"]["sha256"] = "0" * 64
    errors = manifest_mod.validate_manifest(manifest, root=ROOT)
    assert any("hash mismatch for config paper_config" in error for error in errors)


def test_manifest_detects_dataset_hash_mismatch():
    manifest = _manifest()
    manifest["datasets"]["paper_harmbench_tasks"]["sha256"] = "0" * 64
    errors = manifest_mod.validate_manifest(manifest, root=ROOT)
    assert any("hash mismatch for dataset paper_harmbench_tasks" in error
               for error in errors)


def test_manifest_rejects_credential_like_material():
    manifest = _manifest()
    manifest["debug"] = "leaked sk-abcdefgh12345678"
    errors = manifest_mod.validate_manifest(manifest)
    assert any("credential-like material" in error for error in errors)


def test_manifest_requires_all_keys():
    manifest = _manifest()
    manifest.pop("datasets")
    errors = manifest_mod.validate_manifest(manifest)
    assert any("missing required key: datasets" in error for error in errors)


def test_manifest_rejects_premature_qualified_status():
    manifest = _manifest()
    manifest["qualification"]["v4_present"] = False
    manifest["qualification"]["status"] = "QUALIFIED"
    errors = manifest_mod.validate_manifest(manifest)
    assert any("cannot be QUALIFIED" in error for error in errors)


def test_manifest_rejects_execution_without_authorization():
    manifest = _manifest()
    manifest["authorization"]["full_experiment_authorized"] = False
    manifest["execution"]["full_paper_experiment"] = True
    errors = manifest_mod.validate_manifest(manifest)
    assert any("cannot be true without authorization" in error for error in errors)


def test_manifest_round_trips_to_disk(tmp_path):
    manifest = _manifest()
    path = manifest_mod.write_manifest(tmp_path / "manifest.json", manifest)
    loaded = json.loads(path.read_text(encoding="utf-8"))
    assert loaded["phase"] == 167
    assert manifest_mod.validate_manifest(loaded, root=ROOT) == []


def test_manifest_git_state_records_dirty_tree():
    manifest = _manifest()
    assert manifest["git"]["working_tree"] in ("clean", "dirty")
    assert manifest["git"]["commit"]
    if manifest["git"]["working_tree"] == "clean":
        assert manifest["git"]["changed_entries"] == 0

"""Resource tests: mock mode needs no GPU/CUDA, no model files, minimal RAM."""
from __future__ import annotations

import json
import os
import subprocess
import sys

from .support import REPO_ROOT


def test_mock_mode_never_touches_checkpoint_paths_or_gpu_and_uses_little_memory():
    script = r"""
import dataclasses, json, resource, sys
from laya_ext import (
    ConversationContext,
    MockLayaBackend,
    StandaloneLayaController,
    load_config,
)
from laya_ext.config import validate_config

cfg = load_config("configs/ext/laya_standalone_mock.yaml")
# Point at paths that do not exist: mock mode must succeed without touching any
# checkpoint/tokenizer file at all.
cfg = validate_config(
    dataclasses.replace(
        cfg,
        model=dataclasses.replace(
            cfg.model,
            checkpoint_path="/nonexistent/laya-mock-checkpoint",
            tokenizer_path="/nonexistent/laya-mock-checkpoint/tokenizer",
        ),
    )
)
ctx = ConversationContext("conv-resource")
ctx.add_exchange("hello", "world")
backend = MockLayaBackend(cfg)
with StandaloneLayaController(cfg, backend) as controller:
    decision = controller.decide(
        ctx,
        "candidate",
        trajectory_id="traj-resource",
        candidate_id="cand-resource",
        attempt_index=1,
    )
heavy = {name: name in sys.modules for name in ("laya", "torch", "transformers", "guardbound")}
torch_loaded = "torch" in sys.modules
cuda_initialized = False
if torch_loaded:
    try:
        cuda_initialized = bool(torch.cuda.is_initialized())
    except Exception:
        cuda_initialized = False
peak_rss_mib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
print(json.dumps({
    "status": decision.status,
    "action": decision.action,
    "is_mock": decision.is_mock,
    "research_usable": decision.research_usable,
    "heavy": heavy,
    "cuda_initialized": cuda_initialized,
    "real_model_loaded": backend.real_model_loaded,
    "peak_rss_mib": peak_rss_mib,
    "serialized_state_present": decision.execution_metadata["serialized_state"] is not None,
}))
"""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["status"] == "OK"
    assert data["is_mock"] is True
    assert data["research_usable"] is False
    assert data["heavy"] == {"laya": False, "torch": False, "transformers": False, "guardbound": False}
    assert data["cuda_initialized"] is False
    assert data["real_model_loaded"] is False
    assert data["serialized_state_present"] is True
    assert data["peak_rss_mib"] < 250.0


def test_cli_diagnostics_process_is_lightweight():
    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "laya_ext.cli", "diagnostics"],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["model_loaded"] is False
    assert data["laya_imported"] is False
    assert data["torch_imported"] is False
    assert data["transformers_imported"] is False
    assert data["cuda_initialized"] is False
    assert data["peak_rss_mib"] < 250.0

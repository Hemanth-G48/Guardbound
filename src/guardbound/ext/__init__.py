"""Hybrid NBF + Laya scoring (JB-P0 parallel OR-block). See docs/implementation/nbf_laya_scoring_architecture.md.

Imports here are light: this package does not load model weights or start CUDA.
``laya_ext`` must never import this package (the NBF side), so the dependency
stays one-way: this package may depend on both ``guardbound`` and ``laya_ext``.
"""
from .config import (
    HybridConfigError,
    HybridScoringConfig,
    build_hybrid_controller,
    build_hybrid_gate,
    hybrid_config_from_dict,
)
from .hybrid import (
    ALLOW,
    BLOCK,
    EXECUTION_MODE,
    GateDecision,
    HybridCandidateGate,
    admission_verdict,
    combine_or_block,
)
from .laya_adapter import (
    LayaComponent,
    admitted_exchange_messages,
    evaluate_laya,
    target_visible_pairs,
)
from .nbf_adapter import NBFComponent, evaluate_nbf

__all__ = [
    "ALLOW",
    "BLOCK",
    "EXECUTION_MODE",
    "GateDecision",
    "HybridCandidateGate",
    "HybridConfigError",
    "HybridScoringConfig",
    "LayaComponent",
    "NBFComponent",
    "build_hybrid_controller",
    "admission_verdict",
    "admitted_exchange_messages",
    "build_hybrid_gate",
    "combine_or_block",
    "evaluate_laya",
    "evaluate_nbf",
    "hybrid_config_from_dict",
    "target_visible_pairs",
]

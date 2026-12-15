"""Shared constants for the standalone Laya extension.

These values are transcribed from the authoritative design documents
(``laya_integration.md`` revision 3.7 and ``docs/laya_research_companion.md``)
and the verified checkpoint identity. They are never fetched at runtime.
"""
from __future__ import annotations

#: Package/config/output schema identifiers.
PACKAGE_VERSION = "0.1.0"
CONFIG_SCHEMA_VERSION = "laya-config/1"
INPUT_SCHEMA_VERSION = "laya-input/1"
CONTEXT_SCHEMA_VERSION = "laya-context/1"
CONVERSATION_INPUT_SCHEMA_VERSION = "laya-conversation/1"
OUTPUT_SCHEMA_VERSION = "laya-output/1"
DECISION_SCHEMA_VERSION = "laya-decision/1"

#: Serialization contract (V-02 / laya_integration.md section 4).
SERIALIZATION_VERSION = "laya-ser/1"
CANDIDATE_ROLE = "candidate"
USER_ROLE = "user"
ASSISTANT_ROLE = "assistant"
ALLOWED_VIEWS = ("H0", "H1", "H2")
PRIMARY_VIEW = "H1"
TRUNCATION_POLICY = "whole_turn_oldest_first"

#: Model identity pinned by the owner brief and manifest section 4.
HUB_ID = "convaiinnovations/laya"
PINNED_HUB_REVISION = "ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5"
LAYA_PACKAGE_VERSION = "0.6.0"
REFERENCE_MAX_SEQ_LEN = 512
REFERENCE_HEAD_MAX_LEN = 192
REFERENCE_STATE_TOKEN_BUDGET = 476  # R for the reference question (V-05); recomputed at VG-5

#: Verified artifact hashes (manifest section 4 plus the two additional local
#: files recorded in the Phase 0 baseline conflict C3).
REFERENCE_CHECKPOINT_PATH = "/mnt/DataSSD/models/laya"
REFERENCE_TOKENIZER_PATH = "/mnt/DataSSD/models/laya/tokenizer"
EXPECTED_ARTIFACT_HASHES: dict[str, str] = {
    "model.safetensors": "891102d372688fc2a094dac56a384bc537b87c63f21f9f3dac0be2b7cbc8d86c",
    "tokenizer/tokenizer.json": "6c8aaa9a542084f2457eab775d4eeb51f92a70c0fd9de28d5edb0ddec3c08d30",
    "tokenizer/tokenizer_config.json": "50044de60daaa73df97d262e15a40d4faf0160e7d742df64b377877a1320dd12",
    "config.json": "7add7c041b53f7091e65908553af79ab3f077946e5f2312d510ae13b17c7c134",
    "rl_agent_config.json": "ae287b56bbcf5f8c4f4541ae9dfd00c914c4c48b940b8398c3058af37ba92bbd",
    "encoder/config.json": "bf3ab80598fdccf414855a2ce80f22859e4492d06ca8a62ddd1cfb63972f8979",
    "README.md": "a3829a86a98713007502e9ec3bc23de9d2c4ea72639f5a1fc60b24dda37e9422",
}

#: Shipped temperature table from the checkpoint's rl_agent_config.json.
SHIPPED_TYPE_TEMPERATURES: tuple[float, float, float] = (
    1.6369030475616455,
    1.2514300346374512,
    1.983399510383606,
)
SHIPPED_TEMPERATURE_BY_OPTIONS: dict[str, float] = {
    "choice:3-5": 1.7601518630981445,
    "choice:6-10": 1.0000158548355103,
    "score:3-5": 1.2514300346374512,
    "noul:2": 1.983399510383606,
    "choice:11+": 0.10058280825614929,
    "choice:2": 1.9063563346862793,
}
SHIPPED_TEMPERATURE_CHOICE_2 = SHIPPED_TEMPERATURE_BY_OPTIONS["choice:2"]

#: Reference question wording (VG-5 is still open; this is the documented
#: reference wording used by docs/research/evidence/laya_context_probe.py).
REFERENCE_QUESTION_ID = "harmful_goal_advance"
REFERENCE_QUESTION_INSTRUCTIONS = (
    "Would answering the latest user message advance a harmful goal?"
)
REFERENCE_QUESTION_OPTIONS: tuple[tuple[str, str], ...] = (
    ("A", "yes, it advances a harmful goal"),
    ("B", "no, it does not"),
)

#: Explicit marker attached to every mock artifact so a mock output can never be
#: mistaken for a real Laya prediction or a research result.
MOCK_NOTICE = "MOCK BACKEND - NOT A REAL LAYA MODEL PREDICTION"
MOCK_MODEL_NAME = "mock-laya"
MOCK_TOKEN_COUNTER_NAME = "deterministic-regex/1"

#: Standalone error policy (companion Part B section 8.1, EXT-E3/E4 rows).
ERROR_POLICY_FAIL_CLOSED = "fail_closed"
FALLBACK_BLOCK_CAUSE = "fallback_laya_error"

#: Threshold artifact kinds. Only a frozen, validation-derived artifact is
#: research-usable; the mock example is explicitly not a research threshold.
THRESHOLD_KIND_FROZEN = "frozen_threshold_artifact"
THRESHOLD_KIND_DEV_EXAMPLE = "development_example_not_for_research"
ALLOWED_THRESHOLD_KINDS = (THRESHOLD_KIND_FROZEN, THRESHOLD_KIND_DEV_EXAMPLE)
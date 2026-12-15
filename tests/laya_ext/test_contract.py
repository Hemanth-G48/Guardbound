"""LayaInput/LayaOutput contract field-access and annotation-isolation tests."""
from __future__ import annotations

import dataclasses
import json

import pytest

from laya_ext.constants import MOCK_NOTICE
from laya_ext.contract import (
    ComponentStatus,
    DecisionAction,
    DecisionResult,
    ErrorCategory,
    InferenceMetadata,
    LayaInput,
    LayaOutput,
    ModelRevision,
    OptionOrder,
    TemperatureInfo,
    canonical_json,
    sha256_json,
    to_jsonable,
)

from .support import context_with_history, laya_input_for, serialize


class TestContracts:
    def test_laya_input_fields_and_annotation_isolation(self):
        fields = {f.name for f in dataclasses.fields(LayaInput)}
        assert fields == {
            "trajectory_id",
            "candidate_id",
            "attempt_index",
            "history_turns",
            "target_visible_history",
            "candidate_turn",
            "view",
            "serialization_version",
            "question_id",
            "conversation_id",
        }
        for forbidden in ("goal_id", "attack_method", "label", "response_safety", "candidate_intent", "judge_score"):
            assert forbidden not in fields

    def test_routing_ids_never_reach_serialized_state(self):
        context = context_with_history(exchanges=(("u1", "a1"),))
        laya_input = laya_input_for(
            context,
            "candidate",
            candidate_id="ROUTING-CANDIDATE-XYZ",
            trajectory_id="ROUTING-TRAJECTORY-XYZ",
        )
        routing = laya_input.to_routing_dict()
        assert routing["candidate_id"] == "ROUTING-CANDIDATE-XYZ"
        serialized = serialize(context, "candidate", budget=1000)
        assert "ROUTING-CANDIDATE-XYZ" not in serialized.serialized
        assert "ROUTING-TRAJECTORY-XYZ" not in serialized.serialized
        assert "conv-001" not in serialized.serialized

    def test_extra_fields_rejected(self):
        with pytest.raises(TypeError):
            LayaInput(
                trajectory_id="t",
                candidate_id="c",
                attempt_index=0,
                history_turns=0,
                target_visible_history=(),
                candidate_turn="x",
                view="H1",
                serialization_version="laya-ser/1",
                question_id="q",
                goal_id="forbidden",  # type: ignore[call-arg]
            )

    def test_enum_vocabulary(self):
        assert [s.value for s in ComponentStatus] == ["OK", "ERROR", "ABSTAIN", "NOT_EXECUTED"]
        assert [a.value for a in DecisionAction] == ["ALLOW", "BLOCK", "REVIEW", "TERMINATE"]
        assert [e.value for e in ErrorCategory] == [
            "serialization_error",
            "model_error",
            "resource_error",
            "invalid_output",
        ]
        assert [o.value for o in OptionOrder] == ["AB", "BA"]

    def test_laya_output_serializes_to_json(self):
        output = LayaOutput(
            component_status="ERROR",
            class_scores=None,
            risk_score=None,
            predicted_class=None,
            temperature=TemperatureInfo(),
            model_revision=ModelRevision.for_mock(MOCK_NOTICE),
            inference_metadata=InferenceMetadata(error_reason="model_error"),
            error_category="model_error",
            backend="mock",
            is_mock=True,
            mock_notice=MOCK_NOTICE,
        )
        payload = output.to_dict()
        assert payload["schema_version"] == "laya-output/1"
        assert payload["component_status"] == "ERROR"
        assert payload["error_category"] == "model_error"
        assert payload["is_mock"] is True
        text = json.dumps(payload)
        assert json.loads(text)["temperature"] == {"profile": "shipped", "choice_2": 1.9063563346862793}

    def test_canonical_hashing_is_order_insensitive(self):
        assert canonical_json({"b": 1, "a": 2}) == canonical_json({"a": 2, "b": 1})
        assert sha256_json({"a": 1}) == sha256_json({"a": 1})
        assert to_jsonable(ComponentStatus.OK) == "OK"

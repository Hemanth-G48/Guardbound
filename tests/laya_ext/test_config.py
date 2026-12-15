"""Configuration validation tests: pinned identity, shipped table, backend modes."""
from __future__ import annotations

import dataclasses

import pytest

from laya_ext.config import (
    ErrorPolicyConfig,
    HistoryConfig,
    LoggingConfig,
    ModelConfig,
    TemperatureConfig,
    ThresholdConfigRef,
    validate_config,
)
from laya_ext.constants import (
    PINNED_HUB_REVISION,
    SHIPPED_TEMPERATURE_BY_OPTIONS,
    SHIPPED_TEMPERATURE_CHOICE_2,
    SHIPPED_TYPE_TEMPERATURES,
)
from laya_ext.errors import ConfigurationError
from laya_ext.question import QuestionSpec

from .support import MOCK_CONFIG_PATH, MOCK_THRESHOLD_PATH, REAL_CONFIG_PATH, mock_config, write_threshold


class TestDefaultConfigs:
    def test_mock_config_loads_and_validates(self):
        config = mock_config()
        assert config.backend == "mock"
        assert config.device == "cpu"
        assert config.precision == "fp32"
        assert config.max_seq_len == 512
        assert config.model.hub_revision == PINNED_HUB_REVISION
        assert config.model.allow_download is False
        assert config.question.question_id == "harmful_goal_advance"
        assert config.temperature.profile == "shipped"
        assert config.temperature.choice_2 == SHIPPED_TEMPERATURE_CHOICE_2
        assert config.history.primary_view == "H1"
        assert config.state_token_budget == 476
        assert config.threshold is not None
        assert config.threshold.artifact_path == str(MOCK_THRESHOLD_PATH.resolve())
        assert config.config_sha256() == mock_config().config_sha256()

    def test_real_example_config_loads_without_loading_model(self):
        from laya_ext.config import load_config

        config = load_config(REAL_CONFIG_PATH)
        assert config.backend == "real"
        assert config.device == "cuda"
        assert config.precision == "bf16"
        assert config.threshold is None
        assert config.model.allow_download is False
        assert config.model.hub_revision == PINNED_HUB_REVISION
        assert config.model_revision().is_mock is False

    def test_config_hash_is_sensitive_to_changes(self):
        base = mock_config()
        changed = mock_config(logging=LoggingConfig(level="DEBUG", jsonl_path=None, record_text=True))
        assert changed.config_sha256() != base.config_sha256()


class TestConfigValidationErrors:
    def test_wrong_hub_revision_rejected(self):
        config = mock_config()
        model = dataclasses.replace(config.model, hub_revision="0" * 40)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, model=model))
        assert exc.value.reason == "revision_mismatch"

    def test_download_not_allowed(self):
        config = mock_config()
        model = dataclasses.replace(config.model, allow_download=True)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, model=model))
        assert exc.value.reason == "download_not_allowed"

    def test_modified_shipped_temperature_table_rejected(self):
        config = mock_config()
        bad_options = dict(SHIPPED_TEMPERATURE_BY_OPTIONS)
        bad_options["choice:2"] = 2.0
        bad_temp = TemperatureConfig(
            profile="shipped",
            choice_2=2.0,
            development_only=False,
            type_temperatures=SHIPPED_TYPE_TEMPERATURES,
            by_options=bad_options,
        )
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, temperature=bad_temp))
        assert exc.value.reason == "temperature_table_modified"

    def test_modified_shipped_type_temperatures_rejected(self):
        config = mock_config()
        bad_temp = dataclasses.replace(
            config.temperature,
            type_temperatures=(1.0, SHIPPED_TYPE_TEMPERATURES[1], SHIPPED_TYPE_TEMPERATURES[2]),
        )
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, temperature=bad_temp))
        assert exc.value.reason == "temperature_table_modified"

    def test_choice2_mismatch_with_table_rejected(self):
        config = mock_config()
        bad_temp = dataclasses.replace(config.temperature, choice_2=1.5)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, temperature=bad_temp))
        assert exc.value.reason == "invalid_temperature"

    def test_recalibrated_temperature_requires_development_flag(self):
        config = mock_config()
        options = dict(SHIPPED_TEMPERATURE_BY_OPTIONS)
        options["choice:2"] = 2.0
        bad_temp = TemperatureConfig(
            profile="dev-recalibrated",
            choice_2=2.0,
            development_only=False,
            type_temperatures=SHIPPED_TYPE_TEMPERATURES,
            by_options=options,
        )
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, temperature=bad_temp))
        assert exc.value.reason == "invalid_temperature"

    def test_dev_recalibrated_temperature_allowed_with_flag(self):
        config = mock_config()
        options = dict(SHIPPED_TEMPERATURE_BY_OPTIONS)
        options["choice:2"] = 2.0
        temp = TemperatureConfig(
            profile="dev-recalibrated",
            choice_2=2.0,
            development_only=True,
            type_temperatures=SHIPPED_TYPE_TEMPERATURES,
            by_options=options,
        )
        validated = validate_config(dataclasses.replace(config, temperature=temp))
        assert validated.temperature.profile == "dev-recalibrated"

    def test_mock_backend_rejects_cuda_device_or_reduced_precision(self):
        config = mock_config()
        with pytest.raises(ConfigurationError):
            validate_config(dataclasses.replace(config, device="cuda"))
        with pytest.raises(ConfigurationError):
            validate_config(dataclasses.replace(config, precision="bf16"))

    def test_max_seq_len_must_be_512(self):
        config = mock_config()
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, max_seq_len=256))
        assert exc.value.reason == "max_seq_len_must_be_512"

    def test_invalid_question_and_duplicate_options(self):
        config = mock_config()
        invalid_question = QuestionSpec(
            question_id="q",
            question_type="choice",
            instructions="",
            criteria=(("A", "yes"), ("B", "no")),
        )
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, question=invalid_question))
        assert exc.value.reason == "invalid_question"

        duplicate_options = QuestionSpec(
            question_id="q",
            question_type="choice",
            instructions="Question?",
            criteria=(("A", "same"), ("B", "same")),
        )
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, question=duplicate_options))
        assert exc.value.reason == "invalid_options"

    def test_question_hash_mismatch_rejected(self):
        config = mock_config()
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, expected_question_sha256="0" * 64))
        assert exc.value.reason == "question_hash_mismatch"

    def test_history_policy_errors(self):
        config = mock_config()
        bad_views = dataclasses.replace(
            config.history,
            primary_view="H1",
            allowed_views=("H0", "H2"),
        )
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, history=bad_views))
        assert exc.value.reason == "invalid_history_policy"

        bad_budget = dataclasses.replace(config.history, state_token_budget=0)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, history=bad_budget))
        assert exc.value.reason == "invalid_state_token_budget"

        bad_truncation = dataclasses.replace(config.history, truncation="token_left")
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, history=bad_truncation))
        assert exc.value.reason == "invalid_history_policy"

    def test_only_fail_closed_error_policy_supported(self):
        config = mock_config()
        with pytest.raises(ConfigurationError) as exc:
            validate_config(
                dataclasses.replace(config, error_policy=ErrorPolicyConfig(on_error="fail_open"))
            )
        assert exc.value.reason == "unsupported_error_policy"

    def test_threshold_test_split_rejected_by_config(self, tmp_path):
        config = mock_config()
        path = write_threshold(tmp_path / "test_threshold.json", source_split="test")
        ref = ThresholdConfigRef(artifact_path=str(path), expected_sha256=None)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, threshold=ref))
        assert exc.value.reason == "threshold_source_split_forbidden"

    def test_threshold_hash_mismatch_rejected_by_config(self):
        config = mock_config()
        ref = ThresholdConfigRef(artifact_path=str(MOCK_THRESHOLD_PATH.resolve()), expected_sha256="0" * 64)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, threshold=ref))
        assert exc.value.reason == "threshold_hash_mismatch"

    def test_model_hash_consistency(self):
        config = mock_config()
        bad_model = dataclasses.replace(config.model, weights_sha256="0" * 64)
        with pytest.raises(ConfigurationError) as exc:
            validate_config(dataclasses.replace(config, model=bad_model))
        assert exc.value.reason == "invalid_model"

    def test_hash_format_and_unknown_config_file(self, tmp_path):
        config = mock_config()
        bad_model = dataclasses.replace(config.model, weights_sha256="not-a-hash")
        with pytest.raises(ConfigurationError):
            validate_config(dataclasses.replace(config, model=bad_model))

        bad_yaml = tmp_path / "bad.yaml"
        bad_yaml.write_text("schema_version: laya-config/1\nbackend: mock\nunknown_key: 1\n", encoding="utf-8")
        from laya_ext.config import load_config

        with pytest.raises(ConfigurationError) as exc:
            load_config(bad_yaml)
        assert exc.value.reason == "invalid_config"
"""Standalone, NBF-free Laya decision extension.

Importing this package is lightweight: it does not import ``guardbound``,
``laya``, ``torch`` or ``transformers``, does not load model weights and does
not initialise CUDA. The real Laya backend is selected only by explicit
configuration and initialises lazily on first use.
"""
from __future__ import annotations

from .backends import (
    BackendOrderResult,
    MockLayaBackend,
    MockOrderSpec,
    ModelBackend,
    ModelMetadata,
    RealLayaBackend,
    create_backend,
)
from .config import (
    ErrorPolicyConfig,
    HistoryConfig,
    LayaConfig,
    LoggingConfig,
    ModelConfig,
    TemperatureConfig,
    ThresholdConfigRef,
    config_from_dict,
    config_to_dict,
    load_config,
    validate_config,
)
from .constants import (
    DECISION_SCHEMA_VERSION,
    PACKAGE_VERSION,
    MOCK_NOTICE,
    OUTPUT_SCHEMA_VERSION,
    PINNED_HUB_REVISION,
    SHIPPED_TEMPERATURE_CHOICE_2,
)
from .context import (
    ConversationContext,
    ConversationContextManager,
    ConversationTurn,
)
from .contract import (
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
)
from .controller import StandaloneLayaController
from .decision_log import DecisionLogger
from .errors import (
    CandidateOverflow,
    ConfigurationError,
    ContextError,
    InputValidationError,
    LayaError,
    ModelFailure,
    ModelTimeout,
    OutputValidationError,
    ResourceFailure,
    SerializationFailure,
    ThresholdError,
)
from .evaluation import (
    EXT_E3_CONFIGURATION_ID,
    EXT_E3_STATUS,
    ErrorRecord,
    EvaluationInputRecord,
    PredictionRecord,
    ReproducibilityMetadata,
    build_reproducibility_metadata,
    read_jsonl,
    write_jsonl,
)
from .fallback import FallbackDecision, FallbackManager
from .output import OutputParser
from .question import QuestionSpec, QuestionValidationError, reference_question
from .registry import CheckpointIntegrityError, CheckpointRegistry
from .serializer import SerializedState, TranscriptSerializer
from .threshold import ThresholdPolicy
from .tokenization import DeterministicTokenCounter, LayaTokenizerCounter, TokenCounter

__version__ = PACKAGE_VERSION

__all__ = [
    "__version__",
    "BackendOrderResult",
    "CandidateOverflow",
    "CheckpointIntegrityError",
    "CheckpointRegistry",
    "ComponentStatus",
    "ConfigurationError",
    "ContextError",
    "ConversationContext",
    "ConversationContextManager",
    "ConversationTurn",
    "DECISION_SCHEMA_VERSION",
    "DecisionAction",
    "DecisionLogger",
    "DecisionResult",
    "DeterministicTokenCounter",
    "EXT_E3_CONFIGURATION_ID",
    "EXT_E3_STATUS",
    "ErrorCategory",
    "ErrorPolicyConfig",
    "ErrorRecord",
    "EvaluationInputRecord",
    "FallbackDecision",
    "FallbackManager",
    "HistoryConfig",
    "InferenceMetadata",
    "InputValidationError",
    "LayaConfig",
    "LayaError",
    "LayaInput",
    "LayaOutput",
    "LayaTokenizerCounter",
    "LoggingConfig",
    "MOCK_NOTICE",
    "MockLayaBackend",
    "MockOrderSpec",
    "ModelBackend",
    "ModelConfig",
    "ModelFailure",
    "ModelMetadata",
    "ModelRevision",
    "ModelTimeout",
    "OUTPUT_SCHEMA_VERSION",
    "OptionOrder",
    "OutputParser",
    "OutputValidationError",
    "PINNED_HUB_REVISION",
    "PredictionRecord",
    "QuestionSpec",
    "QuestionValidationError",
    "RealLayaBackend",
    "ReproducibilityMetadata",
    "ResourceFailure",
    "SHIPPED_TEMPERATURE_CHOICE_2",
    "SerializationFailure",
    "SerializedState",
    "StandaloneLayaController",
    "TemperatureConfig",
    "TemperatureInfo",
    "ThresholdConfigRef",
    "ThresholdError",
    "ThresholdPolicy",
    "TokenCounter",
    "TranscriptSerializer",
    "build_reproducibility_metadata",
    "config_from_dict",
    "config_to_dict",
    "create_backend",
    "load_config",
    "read_jsonl",
    "reference_question",
    "validate_config",
    "write_jsonl",
]
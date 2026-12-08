"""Candidate generation (owner Long): shared model client, mock client.

Generation code only sees question + visible table context. It must never
import evaluation code or read gold/label files (checked by CI and by
tests/test_generation_isolation.py).
"""

from src.generation.mock_client import MockModelClient
from src.generation.model_client import (
    GenerationConfig,
    InvalidRequestError,
    Message,
    ModelCallError,
    ModelClient,
    ModelClientError,
    ModelRequest,
    ModelResponse,
)

__all__ = [
    "GenerationConfig",
    "InvalidRequestError",
    "Message",
    "MockModelClient",
    "ModelCallError",
    "ModelClient",
    "ModelClientError",
    "ModelRequest",
    "ModelResponse",
]

"""
Every vision call carries a timeout, so a hung provider cannot hold a request
open forever. The client library is replaced by a mock.
"""
import base64
import sys
from unittest.mock import MagicMock, patch

import pytest

from core.providers import GeminiProvider, OllamaProvider, OpenRouterProvider

IMAGE = base64.b64encode(b"image").decode()


@pytest.mark.parametrize("make", [
    lambda: GeminiProvider("key"), lambda: OpenRouterProvider("key"), OllamaProvider,
], ids=["gemini", "openrouter", "ollama"])
def test_every_call_has_a_timeout_and_no_retries(make):
    openai = MagicMock()
    with patch.dict(sys.modules, {"openai": openai}):
        create = openai.OpenAI.return_value.chat.completions.create
        create.return_value.choices[0].message.content = "{}"
        make().call("model", "system", "text", IMAGE)
    assert 0 < create.call_args.kwargs["timeout"] < 55
    assert openai.OpenAI.call_args.kwargs["max_retries"] == 0

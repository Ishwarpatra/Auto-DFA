"""
Every vision call carries a timeout, so a hung provider cannot hold a request
open forever. The provider libraries are replaced by mocks.
"""
import base64
import sys
from unittest.mock import MagicMock, patch

from core.providers import GeminiProvider, OpenRouterProvider

IMAGE = base64.b64encode(b"image").decode()


def test_gemini_call_has_a_timeout():
    genai = MagicMock()
    google = MagicMock(generativeai=genai)
    with patch.dict(sys.modules, {"google": google, "google.generativeai": genai}):
        generate = genai.GenerativeModel.return_value.generate_content
        generate.return_value.text = "{}"
        GeminiProvider("key").call("model", "system", "text", IMAGE)
    assert 0 < generate.call_args.kwargs["request_options"]["timeout"] < 55


def test_openrouter_call_has_a_timeout_and_no_retries():
    openai = MagicMock()
    with patch.dict(sys.modules, {"openai": openai}):
        create = openai.OpenAI.return_value.chat.completions.create
        create.return_value.choices[0].message.content = "{}"
        OpenRouterProvider("key").call("model", "system", "text", IMAGE)
    assert 0 < create.call_args.kwargs["timeout"] < 55
    assert openai.OpenAI.call_args.kwargs["max_retries"] == 0

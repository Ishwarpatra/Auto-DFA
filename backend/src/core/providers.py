"""
The services that can read a diagram picture: Ollama on this machine, Google
Gemini and OpenRouter. All three are spoken to with the `openai` library.

No model name is written here. A model is used only when the configuration names
it, so nothing is paid for unasked and a retired name cannot linger in the code.
"""

import json
import os
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from urllib.parse import urlsplit

# Seconds one vision call may take before it is abandoned.
REQUEST_TIMEOUT = 50


class VisionProvider(ABC):
    """Abstract Base Class for Vision-Language model providers."""

    @abstractmethod
    def get_models(self) -> List[str]:
        """The vision models to try, in order."""

    @abstractmethod
    def call(
        self, model: str, system_prompt: str, user_text: str, image_b64: str,
        mime_type: str = "image/jpeg", timeout: float = REQUEST_TIMEOUT, schema: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Send the picture and return the parsed JSON reply. ValueError if it is not JSON."""

    def is_rate_limit_daily(self, error: Exception) -> bool:
        """Check if the error corresponds to a rate/quota exhaustion."""
        msg = str(error).lower()
        return "429" in msg or "402" in msg or "limit" in msg or "quota" in msg


class OpenAICompatibleProvider(VisionProvider):
    """A service that answers OpenAI-style chat requests."""

    base_url: str
    # The environment variable that names the models, comma-separated.
    models_variable: str
    headers: Dict[str, str] = {}

    def __init__(self, api_key: str):
        from openai import OpenAI
        self.api_key = api_key
        # The client retries twice by default, which would triple the wait.
        self.client = OpenAI(base_url=self.base_url, api_key=api_key, max_retries=0)

    def get_models(self) -> List[str]:
        names = os.environ.get(self.models_variable, "").split(",")
        return [name.strip() for name in names if name.strip()]

    def call(
        self, model: str, system_prompt: str, user_text: str, image_b64: str,
        mime_type: str = "image/jpeg", timeout: float = REQUEST_TIMEOUT, schema: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        response_format: Dict[str, Any] = (
            {"type": "json_schema", "json_schema": {"name": "diagram_reading", "schema": schema}}
            if schema else {"type": "json_object"}
        )
        response = self.client.chat.completions.create(
            extra_headers=self.headers,
            model=model,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_b64}"}},
                    ],
                },
            ],
            response_format=response_format,  # type: ignore[call-overload]
            timeout=timeout,
        )
        content = (response.choices[0].message.content or "").strip()
        # Some models fence the JSON as Markdown even when told not to.
        return json.loads(content.removeprefix("```json").removeprefix("```").removesuffix("```"))


class GeminiProvider(OpenAICompatibleProvider):
    """Google Gemini, through its OpenAI-compatible address."""

    base_url = "https://generativelanguage.googleapis.com/v1beta/openai/"
    models_variable = "GEMINI_VISION_MODEL"


class OpenRouterProvider(OpenAICompatibleProvider):
    """OpenRouter vision provider for multi-model access."""

    base_url = "https://openrouter.ai/api/v1"
    models_variable = "OPENROUTER_VISION_MODEL"
    headers = {"HTTP-Referer": "https://autodfa.local", "X-Title": "Auto-DFA Vision Engine"}


class OllamaProvider(OpenAICompatibleProvider):
    """A model on this machine or one of yours, through Ollama."""

    models_variable = "OLLAMA_VISION_MODEL"

    def __init__(self):
        # OLLAMA_URL is the setting the command-line repair tool uses: only its server is taken.
        parts = urlsplit(os.environ.get("OLLAMA_URL") or "http://localhost:11434")
        self.base_url = f"{parts.scheme}://{parts.netloc}/v1"
        super().__init__("ollama")  # the client wants a key; Ollama ignores it
        self.api_key = ""  # not a secret, so there is nothing to blank in the log

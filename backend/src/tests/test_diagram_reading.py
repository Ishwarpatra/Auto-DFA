"""
Reading a state diagram from a picture (issue #6).

No test here calls a model: every provider is a fake.
"""
import logging
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import api
from core.providers import VisionProvider
from core.vision import VisionAgent

PNG = b"\x89PNG\r\n\x1a\n" + b"picture"


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    api.limiter.reset()
    yield
    api.limiter.reset()


@pytest.fixture(autouse=True)
def no_key():
    with patch("web.security.API_KEY", None):
        yield


class Fake(VisionProvider):
    """Answers each call with the next of `replies`; an exception is raised."""

    def __init__(self, *replies, models=("fake-model",)):
        self.replies = list(replies)
        self.models = list(models)
        self.calls = []

    def get_models(self):
        return self.models

    def is_rate_limit_daily(self, error):
        return False

    def call(self, model, system_prompt, user_text, image_b64, **options):
        self.calls.append((model, options))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return reply


def upload(*providers, content=PNG, content_type="image/png"):
    """POST the picture, with these providers doing the reading."""
    with patch("web.routers.reverse.VisionAgent", lambda: VisionAgent(providers=list(providers))):
        return TestClient(api.app).post(
            "/reverse-engineer", files={"file": ("d.png", content, content_type)}
        )


# ---------------------------------------------------------------------------
# B12: the provider's own words stay in the log
# ---------------------------------------------------------------------------

SECRET = "401 from https://provider.example: account 8812 is over its quota"


@pytest.mark.parametrize("development", [False, True], ids=["production", "development"])
@pytest.mark.parametrize("error", [RuntimeError(SECRET), ValueError(SECRET)], ids=["call fails", "bad reply"])
def test_provider_error_text_is_not_returned(error, development, caplog):
    with patch("web.errors.IS_DEV", development), caplog.at_level(logging.WARNING):
        response = upload(Fake(error))
    assert response.status_code in (422, 503)
    assert "8812" not in response.text and "provider.example" not in response.text
    assert SECRET in caplog.text


def test_a_provider_that_is_down_is_a_503():
    response = upload(Fake(ConnectionError("refused")))
    assert response.status_code == 503
    assert response.json()["detail"]["error_type"] == "ServiceUnavailable"


def test_no_reader_configured_is_a_503_that_names_no_setting():
    response = upload()
    assert response.status_code == 503
    assert response.json()["detail"]["error_type"] == "ServiceUnavailable"
    assert "API_KEY" not in response.text


def test_the_api_key_is_not_logged(caplog):
    provider = Fake(RuntimeError("bad key sk-very-secret"))
    provider.api_key = "sk-very-secret"
    with caplog.at_level(logging.WARNING):
        upload(provider)
    assert "sk-very-secret" not in caplog.text
    assert "bad key ***" in caplog.text

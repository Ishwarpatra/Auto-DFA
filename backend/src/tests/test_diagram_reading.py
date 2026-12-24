"""
Reading a state diagram from a picture (issue #6).

No test here calls a model: every provider is a fake.
"""
import logging
from types import SimpleNamespace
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


# ---------------------------------------------------------------------------
# Strict reading: the model lists arrows, the code builds the machine
# ---------------------------------------------------------------------------

def arrow(source, target, *symbols):
    return {"from": source, "to": target, "symbols": list(symbols)}


def reading(**changes):
    """Strings over {0,1} that end in 1, as a model should report the picture."""
    seen = {
        "is_state_diagram": True,
        "states": ["q0", "q1"],
        "start_states": ["q0"],
        "accept_states": ["q1"],
        "arrows": [
            arrow("q0", "q0", "0"), arrow("q0", "q1", "1"),
            arrow("q1", "q0", "0"), arrow("q1", "q1", "1"),
        ],
    }
    seen.update(changes)
    return seen


def test_the_machine_is_built_from_the_list_of_arrows():
    data = upload(Fake(reading())).json()
    assert data["dfa"]["transitions"] == {"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0", "1": "q1"}}
    assert data["dfa"]["alphabet"] == ["0", "1"]
    assert data["dfa"]["start_state"] == "q0"
    assert data["dfa"]["accept_states"] == ["q1"]
    assert data["problems"] == []


def test_a_label_with_a_comma_is_one_arrow_for_both_symbols():
    seen = reading(states=["q0"], accept_states=[], arrows=[arrow("q0", "q0", "0, 1")])
    assert upload(Fake(seen)).json()["dfa"]["transitions"] == {"q0": {"0": "q0", "1": "q0"}}


def test_numbers_are_taken_as_symbols():
    seen = reading(states=["q0"], accept_states=[], arrows=[arrow("q0", "q0", 0, 1)])
    assert upload(Fake(seen)).json()["dfa"]["alphabet"] == ["0", "1"]


def test_missing_arrows_are_listed_and_never_filled_in():
    seen = reading(arrows=[arrow("q0", "q0", "0"), arrow("q0", "q1", "1"), arrow("q1", "q0", "0")])
    data = upload(Fake(seen)).json()
    assert data["dfa"]["transitions"]["q1"] == {"0": "q0"}
    assert [(p["code"], p["state"], p["symbol"]) for p in data["problems"]] == [("missing_arrow", "q1", "1")]


MANY = [f"q{i}" for i in range(31)]
REFUSED = {
    "not a diagram": ({"is_state_diagram": False, "states": [], "arrows": []}, "not_a_diagram"),
    "two targets": ({"arrows": [arrow("q0", "q0", "0"), arrow("q0", "q1", "0")]}, "two_arrows"),
    "arrow listed twice": ({"arrows": [arrow("q0", "q1", "0"), arrow("q0", "q1", "0")]}, "two_arrows"),
    "symbol twice on one label": ({"arrows": [arrow("q0", "q1", "0,0")]}, "two_arrows"),
    "epsilon sign": ({"arrows": [arrow("q0", "q1", "ε")]}, "epsilon_arrow"),
    "epsilon word": ({"arrows": [arrow("q0", "q1", "Epsilon")]}, "epsilon_arrow"),
    "lambda": ({"arrows": [arrow("q0", "q1", "λ")]}, "epsilon_arrow"),
    "empty label": ({"arrows": [arrow("q0", "q1", "")]}, "epsilon_arrow"),
    "no label": ({"arrows": [arrow("q0", "q1")]}, "arrow_without_label"),
    "no start arrow": ({"start_states": []}, "no_start_arrow"),
    "two start arrows": ({"start_states": ["q0", "q1"]}, "several_start_arrows"),
    "31 states": ({"states": MANY}, "too_many_states"),
    "arrow to nowhere": ({"arrows": [arrow("q0", "ghost", "0")]}, "unknown_state"),
    "unknown accept state": ({"accept_states": ["ghost"]}, "unknown_state"),
    "same name twice": ({"states": ["q0", "q0 "]}, "duplicate_state"),
    "nameless state": ({"states": ["q0", "q1", " "]}, "bad_state_name"),
    "word on an arrow": ({"arrows": [arrow("q0", "q1", "abc")]}, "bad_symbol"),
    "no states": ({"states": []}, "no_states"),
    "no arrows": ({"arrows": []}, "no_arrows"),
    "37 symbols": (
        {"arrows": [arrow("q0", "q1", *"abcdefghijklmnopqrstuvwxyz0123456789A")]}, "too_many_symbols"
    ),
}


@pytest.mark.parametrize("changes,code", REFUSED.values(), ids=REFUSED.keys())
def test_a_picture_that_is_not_one_dfa_gives_a_reason_and_no_machine(changes, code):
    response = upload(Fake(reading(**changes)))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["error_type"] == "DFAValidationError"
    assert code in [p["code"] for p in detail["problems"]]
    assert "dfa" not in response.json() and "transitions" not in response.text


GARBLED = {
    "not json": ValueError("Expecting value: line 1 column 1"),
    "old format": {"states": ["q0"], "transitions": {"q0": {"0": "q0"}}, "start_state": "q0"},
    "a list": [1, 2],
    "yes for true": reading(is_state_diagram="yes"),
}


@pytest.mark.parametrize("reply", GARBLED.values(), ids=GARBLED.keys())
def test_a_reply_of_the_wrong_shape_is_a_422(reply):
    response = upload(Fake(reply))
    assert response.status_code == 422
    assert response.json()["detail"]["problems"][0]["code"] == "unreadable"


@pytest.mark.parametrize("first", [ConnectionError("down"), {"nonsense": True}], ids=["down", "garbled"])
def test_the_next_model_is_tried_when_one_gives_nothing(first):
    second = Fake(reading())
    assert upload(Fake(first), second).status_code == 200
    assert len(second.calls) == 1


def test_a_refused_reading_is_final():
    # Asking again until a model gives a tidy machine would pick the answer, not read it.
    second = Fake(reading())
    assert upload(Fake(reading(start_states=[])), second).status_code == 422
    assert second.calls == []


# ---------------------------------------------------------------------------
# The file is judged by its bytes, and one time limit covers every attempt
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("content,mime", [
    (PNG, "image/png"),
    (b"\xff\xd8\xff\xe0 jpeg", "image/jpeg"),
    (b"RIFF\x00\x00\x00\x00WEBPVP8 ", "image/webp"),
])
def test_the_picture_is_sent_labelled_as_what_it_is(content, mime):
    provider = Fake(reading())
    # The declared type is wrong on purpose.
    assert upload(provider, content=content, content_type="image/jpg").status_code == 200
    assert provider.calls[0][1]["mime_type"] == mime


@pytest.mark.parametrize("content", [b"GIF89a....", b"<svg></svg>", b"%PDF-1.7", b"plain text"])
def test_a_file_that_is_not_a_picture_is_never_sent(content):
    provider = Fake(reading())
    response = upload(provider, content=content)
    assert response.status_code == 400
    assert response.json()["detail"]["error_type"] == "InvalidFileType"
    assert provider.calls == []


def test_one_time_limit_covers_every_attempt():
    clock = [1000.0]

    class Slow(Fake):
        def call(self, *args, **options):
            clock[0] += 30
            return super().call(*args, **options)

    provider = Slow(TimeoutError("slow"), models=("a", "b", "c", "d"))
    # Only the reader's clock: the server's own timers keep running.
    with patch("core.vision.time", SimpleNamespace(monotonic=lambda: clock[0])):
        assert upload(provider).status_code == 503
    assert [options["timeout"] for _, options in provider.calls] == [50, 20]

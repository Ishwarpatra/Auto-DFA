"""
Reading a state diagram from a picture (issue #6).

No test here calls a model: every provider is a fake.
"""
import importlib.util
import itertools
import json
import logging
import random
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import fastapi.routing
import pytest
from fastapi.testclient import TestClient

import api
import core.providers
from core.diagram_reading import check_machine, example_strings, image_type
from core.models import DFA
from core.providers import VisionProvider
from core.teaching.compare import TooLarge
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


# ---------------------------------------------------------------------------
# Which service reads the picture: only one that was named in the configuration
# ---------------------------------------------------------------------------

SETTINGS = (
    "GEMINI_API_KEY", "GEMINI_VISION_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_VISION_MODEL",
    "OLLAMA_VISION_MODEL", "OLLAMA_URL",
)


@pytest.fixture
def openai_library(monkeypatch):
    """The settings are cleared and the client library replaced, so nothing can leave."""
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    library = MagicMock()
    completion = library.OpenAI.return_value.chat.completions.create.return_value
    completion.choices[0].message.content = json.dumps(reading())
    monkeypatch.setitem(sys.modules, "openai", library)
    return library


def models_asked(library):
    return [call.kwargs["model"] for call in library.OpenAI.return_value.chat.completions.create.call_args_list]


def read_with_settings():
    return TestClient(api.app).post("/reverse-engineer", files={"file": ("d.png", PNG, "image/png")})


@pytest.mark.parametrize("key", ["GEMINI_API_KEY", "OPENROUTER_API_KEY"])
def test_a_key_without_a_model_name_sends_nothing(openai_library, monkeypatch, key, caplog):
    monkeypatch.setenv(key, "test-key")
    assert read_with_settings().status_code == 503
    assert models_asked(openai_library) == []
    assert key.replace("API_KEY", "VISION_MODEL") in caplog.text


def test_no_paid_model_is_used_when_the_chosen_one_fails(openai_library, monkeypatch):
    # B13: openai/gpt-4o used to be tried whenever the free models failed.
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setenv("OPENROUTER_VISION_MODEL", "some/model:free")
    openai_library.OpenAI.return_value.chat.completions.create.side_effect = ConnectionError("gone")
    assert read_with_settings().status_code == 503
    assert models_asked(openai_library) == ["some/model:free"]


@pytest.mark.parametrize("prefix,address", [
    ("GEMINI", "https://generativelanguage.googleapis.com/v1beta/openai/"),
    ("OPENROUTER", "https://openrouter.ai/api/v1"),
])
def test_each_cloud_service_is_asked_for_the_models_named(openai_library, monkeypatch, prefix, address):
    monkeypatch.setenv(f"{prefix}_API_KEY", "'test-key' ")
    monkeypatch.setenv(f"{prefix}_VISION_MODEL", " first-model , second-model ")
    create = openai_library.OpenAI.return_value.chat.completions.create
    create.side_effect = [ConnectionError("down"), create.return_value]
    assert read_with_settings().status_code == 200
    assert models_asked(openai_library) == ["first-model", "second-model"]
    assert openai_library.OpenAI.call_args.kwargs == {
        "base_url": address, "api_key": "test-key", "max_retries": 0,
        "http_client": openai_library.DefaultHttpxClient.return_value,
    }
    assert openai_library.DefaultHttpxClient.call_args.kwargs["follow_redirects"] is False
    sent = create.call_args.kwargs
    assert sent["messages"][1]["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert sent["response_format"]["json_schema"]["schema"]["required"][-1] == "arrows"


@pytest.mark.parametrize("configured,address", [
    (None, "http://localhost:11434/v1"),
    # The setting the command-line repair tool already uses, as docker compose sets it.
    ("http://host.docker.internal:11434/api/generate", "http://host.docker.internal:11434/v1"),
])
def test_with_a_local_model_named_pictures_are_sent_nowhere_else(openai_library, monkeypatch, configured, address):
    monkeypatch.setenv("OLLAMA_VISION_MODEL", "local-model")
    for prefix in ("GEMINI", "OPENROUTER"):
        monkeypatch.setenv(f"{prefix}_API_KEY", "test-key")
        monkeypatch.setenv(f"{prefix}_VISION_MODEL", "cloud-model")
    if configured:
        monkeypatch.setenv("OLLAMA_URL", configured)
    openai_library.OpenAI.return_value.chat.completions.create.side_effect = ConnectionError("not running")
    assert read_with_settings().status_code == 503
    assert models_asked(openai_library) == ["local-model"]
    assert [c.kwargs["base_url"] for c in openai_library.OpenAI.call_args_list] == [address]


@pytest.mark.parametrize("fence", ["```json\n%s\n```", "```\n%s\n```", "  %s\n"])
def test_a_fenced_reply_is_read(openai_library, monkeypatch, fence):
    monkeypatch.setenv("OLLAMA_VISION_MODEL", "local-model")
    completion = openai_library.OpenAI.return_value.chat.completions.create.return_value
    completion.choices[0].message.content = fence % json.dumps(reading())
    assert read_with_settings().status_code == 200


# ---------------------------------------------------------------------------
# Nothing a model read is shown as correct: the student confirms, code computes
# ---------------------------------------------------------------------------

def test_a_first_reading_has_no_grammar_no_examples_and_no_model_written_text():
    provider = Fake(reading())
    data = upload(provider).json()
    assert data["status"] == "needs_confirmation"
    assert data["valid"] is False
    assert data["grammar"] is None and data["grammar_formatted"] is None and data["examples"] is None
    assert "description" not in data
    assert "not compared with the image" in data["message"]
    assert len(provider.calls) == 1, "one call reads the picture; nothing else asks a model"


def test_an_incomplete_machine_is_not_described_as_all_strings():
    # Every state accepts, but q0 has no arrow for "1": "1" is rejected.
    seen = reading(states=["q0"], accept_states=["q0"], arrows=[arrow("q0", "q0", "0")])
    seen["states"] = ["q0", "q1"]
    seen["accept_states"] = ["q0", "q1"]
    seen["arrows"] = [arrow("q0", "q1", "0"), arrow("q1", "q1", "1")]
    response = upload(Fake(seen))
    assert response.status_code == 200
    assert "all strings" not in response.text


def machine(**changes):
    """Strings over {0,1} that end in 1, as the student sends it back."""
    dfa = {
        "states": ["q0", "q1"],
        "alphabet": ["0", "1"],
        "start_state": "q0",
        "accept_states": ["q1"],
        "transitions": {"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0", "1": "q1"}},
    }
    dfa.update(changes)
    return dfa


def confirm(dfa, **options):
    return TestClient(api.app).post("/reverse-engineer/confirm", json={"dfa": dfa}, **options)


def test_a_confirmed_machine_gets_a_grammar_and_strings_computed_by_code():
    with patch("web.routers.reverse.VisionAgent", side_effect=AssertionError("no model here")):
        response = confirm(machine())
    data = response.json()
    assert response.status_code == 200
    assert data["status"] == "confirmed_by_user"
    assert data["valid"] is False, "confirmed by a student is not checked by the program"
    assert data["grammar"] == {"S": ["0S", "1A"], "A": ["0S", "1A", ""]}
    assert data["grammar_formatted"].startswith("Start symbol: S")
    assert data["examples"] == {
        "accepted": ["1", "01", "11", "001", "011"],
        "rejected": ["", "0", "00", "10", "000"],
    }
    assert data["problems"] == []
    assert "you confirmed" in data["message"]


def test_missing_arrows_stay_missing_after_confirmation():
    data = confirm(machine(transitions={"q0": {"0": "q0", "1": "q1"}})).json()
    assert data["dfa"]["transitions"] == {"q0": {"0": "q0", "1": "q1"}, "q1": {}}
    assert [p["symbol"] for p in data["problems"]] == ["0", "1"]
    assert "10" in data["examples"]["rejected"] and "11" in data["examples"]["rejected"]


def test_what_a_reading_returns_can_be_sent_straight_back():
    read = upload(Fake(reading())).json()
    assert confirm(read["dfa"]).status_code == 200


@pytest.mark.parametrize("changes,code", [
    ({"start_state": "ghost"}, "unknown_state"),
    ({"accept_states": ["ghost"]}, "unknown_state"),
    ({"transitions": {"q0": {"0": "ghost"}}}, "unknown_state"),
    ({"transitions": {"ghost": {"0": "q0"}}}, "unknown_state"),
    ({"transitions": {"q0": {"2": "q0"}}}, "bad_symbol"),
    ({"alphabet": ["0", "ε"]}, "epsilon_arrow"),
    ({"alphabet": ["0", "10"]}, "bad_symbol"),
    ({"transitions": {"q0": {"0": "q0"}, "q0 ": {"0": "q1"}}}, "two_arrows"),
    ({"states": [f"q{i}" for i in range(31)]}, "too_many_states"),
    ({"states": []}, "no_states"),
    ({"transitions": {}}, "no_arrows"),
])
def test_an_edited_machine_passes_the_same_checks_as_a_reading(changes, code):
    response = confirm(machine(**changes))
    assert response.status_code == 422
    assert code in [p["code"] for p in response.json()["detail"]["problems"]]


def test_a_symbol_on_no_arrow_stays_in_a_confirmed_alphabet():
    data = confirm(machine(alphabet=["0", "1", "2"])).json()
    assert data["dfa"]["alphabet"] == ["0", "1", "2"]
    assert "2" in data["examples"]["rejected"]


def test_confirming_needs_the_key_and_has_a_size_limit():
    with patch("web.security.API_KEY", "test-secret-key"):
        assert confirm(machine()).status_code == 401
        assert confirm(machine(), headers={"X-API-Key": "test-secret-key"}).status_code == 200
    assert confirm(machine(states=["q" * 70_000])).status_code == 413


def test_confirming_runs_off_the_event_loop():
    with patch("fastapi.routing.serialize_response", wraps=fastapi.routing.serialize_response) as on_loop:
        assert confirm(machine()).status_code == 200
    on_loop.assert_not_called()


def brute_force(dfa, max_length):
    """The first five words of each kind, found by trying every word, shortest first."""
    found = {"accepted": [], "rejected": []}
    for length in range(max_length + 1):
        for letters in itertools.product(sorted(dfa.alphabet), repeat=length):
            word = "".join(letters)
            kind = found["accepted" if dfa.accepts(word) else "rejected"]
            if len(kind) < 5:
                kind.append(word)
    return found


def test_example_strings_agree_with_trying_every_string():
    rng = random.Random(6)
    for _ in range(300):
        states = [f"q{i}" for i in range(rng.randint(1, 4))]
        alphabet = ["a", "b"][: rng.randint(1, 2)]
        dfa = DFA(
            states=states,
            alphabet=alphabet,
            # About one arrow in five is missing.
            transitions={s: {a: rng.choice(states) for a in alphabet if rng.random() > 0.2} for s in states},
            start_state=states[0],
            accept_states=[s for s in states if rng.random() > 0.5],
        )
        assert example_strings(dfa) == brute_force(dfa, 2 * len(states) + 2), dfa


def test_example_strings_stay_quick_for_the_largest_machine():
    symbols = list("abcdefghijklmnopqrstuvwxyz0123456789")
    states = [f"q{i}" for i in range(30)]
    # Only words of 29 symbols or more are accepted: a search of all words would never end.
    transitions = {s: {a: states[min(i + 1, 29)] for a in symbols} for i, s in enumerate(states)}
    dfa = DFA(states=states, alphabet=symbols, transitions=transitions, start_state="q0", accept_states=["q29"])
    found = example_strings(dfa)
    assert found["accepted"][0] == "0" * 29 and len(found["accepted"]) == 5


# ---------------------------------------------------------------------------
# The accuracy script (backend/qa/diagram_eval), tried with fake readers only
# ---------------------------------------------------------------------------

EVAL_DIR = Path(__file__).resolve().parents[2] / "qa" / "diagram_eval"


@pytest.fixture(scope="module")
def evaluate():
    spec = importlib.util.spec_from_file_location("diagram_evaluate", EVAL_DIR / "evaluate.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def as_reading(dfa):
    """What a perfect reader would report for this machine."""
    return reading(
        states=dfa["states"],
        start_states=[dfa["start_state"]],
        accept_states=dfa["accept_states"],
        arrows=[arrow(s, t, a) for s, row in dfa["transitions"].items() for a, t in row.items()],
    )


def case(tmp_path, name, answer):
    (tmp_path / f"{name}.png").write_bytes(PNG)
    (tmp_path / f"{name}.json").write_text(json.dumps(answer), encoding="utf-8")


TRUTH = {"kind": "textbook", "set": "score", "dfa": machine()}
SHOULD_REFUSE = {"kind": "refuse", "set": "score", "expect": "refused"}
WRONG_ACCEPT = reading(accept_states=["q0"])
GAP = reading(arrows=[arrow("q0", "q0", "0"), arrow("q0", "q1", "1"), arrow("q1", "q0", "0")])


@pytest.mark.parametrize("answer,reply,outcome", [
    (TRUTH, reading(), "exact"),
    (TRUTH, WRONG_ACCEPT, "silently wrong"),
    (TRUTH, GAP, "wrong, gaps listed"),
    (TRUTH, reading(start_states=[]), "refused"),
    (TRUTH, ConnectionError("down"), "no answer"),
    (SHOULD_REFUSE, reading(start_states=[]), "refused"),
    (SHOULD_REFUSE, reading(), "silently wrong"),
    (SHOULD_REFUSE, {"nonsense": True}, "unreadable reply"),
])
def test_each_run_is_counted_once_and_honestly(evaluate, tmp_path, answer, reply, outcome):
    case(tmp_path, "one", answer)
    cases = evaluate.load_cases(tmp_path)
    results = evaluate.run(cases, VisionAgent(providers=[Fake(reply)]), runs=3)
    assert [r["outcome"] for r in results] == [outcome] * 3


def test_the_report_says_what_was_not_measured(evaluate, tmp_path):
    case(tmp_path, "good", TRUTH)
    case(tmp_path, "bad", {**TRUTH, "kind": "app"})
    cases = evaluate.load_cases(tmp_path)
    provider = Fake(WRONG_ACCEPT, reading())
    report = evaluate.report(evaluate.run(cases, VisionAgent(providers=[provider]), runs=1))
    assert "same language: 0 of 1 machines compared, 0 not measured" in report
    assert "same language: 1 of 1 machines compared, 0 not measured" in report
    assert "app" in report and "textbook" in report
    assert "1 of 1" in report


def test_the_script_asks_nothing_when_no_model_is_named(evaluate, openai_library, capsys):
    assert evaluate.main([]) == 2
    assert "No model is named" in capsys.readouterr().out
    assert models_asked(openai_library) == []


def test_the_committed_answers_are_machines_and_their_pictures_are_there(evaluate):
    cases = evaluate.load_cases(EVAL_DIR / "cases")
    assert {c["kind"] for c in cases} == {"app", "textbook", "refuse"}
    assert {c["set"] for c in cases} == {"tune", "score"}
    for one in cases:
        assert image_type(one["image"].read_bytes()) == "image/png", one["name"]
        if one["kind"] != "refuse":
            check_machine(**one["dfa"])


def test_a_perfect_reader_scores_every_committed_picture(evaluate):
    # Proves the script and the answer files agree. It says nothing about any model.
    cases = evaluate.load_cases(EVAL_DIR / "cases")
    good = [c for c in cases if c["kind"] != "refuse"]
    provider = Fake(*[as_reading(c["dfa"]) for c in good])
    results = evaluate.run(good, VisionAgent(providers=[provider]), runs=1)
    assert {r["outcome"] for r in results} == {"exact"}


def test_an_empty_list_of_providers_means_none(openai_library, monkeypatch):
    # So that a test, or a caller, that passes no services can never reach a real one.
    monkeypatch.setenv("OLLAMA_VISION_MODEL", "local-model")
    assert VisionAgent(providers=[]).providers == []
    assert len(VisionAgent().providers) == 1


def test_a_long_list_of_faults_is_cut_short():
    response = confirm(machine(accept_states=[f"ghost{i}" for i in range(2000)]))
    assert response.status_code == 422
    assert len(response.json()["detail"]["problems"]) == 20


# ---------------------------------------------------------------------------
# What is sent, and where: the real client library against servers on this machine
# ---------------------------------------------------------------------------

@pytest.fixture
def local_server():
    """Start servers on 127.0.0.1 that record each request and answer as told."""
    started = []

    def start(status=200, content=None, headers=()):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                received.append({"path": self.path, "headers": dict(self.headers), "body": body})
                message = {"role": "assistant", "content": content or json.dumps(reading())}
                answer = json.dumps({
                    "id": "x", "object": "chat.completion", "created": 0, "model": "m",
                    "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
                }).encode()
                self.send_response(status)
                for name, value in headers:
                    self.send_header(name, value)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        started.append(server)
        return f"http://127.0.0.1:{server.server_port}", received

    yield start
    for server in started:
        server.shutdown()
        server.server_close()


@pytest.fixture
def bare_environment(monkeypatch):
    for name in (*SETTINGS, "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)


def test_a_local_reading_never_goes_through_a_proxy(local_server, bare_environment, monkeypatch):
    ollama, at_ollama = local_server()
    proxy, at_proxy = local_server()
    monkeypatch.setenv("OLLAMA_VISION_MODEL", "local-model")
    monkeypatch.setenv("OLLAMA_URL", ollama)
    monkeypatch.setenv("HTTP_PROXY", proxy)
    assert read_with_settings().status_code == 200
    assert at_proxy == [] and len(at_ollama) == 1


def test_a_local_server_cannot_send_the_picture_elsewhere(local_server, bare_environment, monkeypatch):
    other, at_other = local_server()
    ollama, at_ollama = local_server(status=307, headers=[("location", f"{other}/v1/chat/completions")])
    monkeypatch.setenv("OLLAMA_VISION_MODEL", "local-model")
    monkeypatch.setenv("OLLAMA_URL", ollama)
    assert read_with_settings().status_code == 503
    assert at_other == [] and len(at_ollama) == 1


OUR_HEADERS = {
    "host", "content-length", "content-type", "accept", "accept-encoding", "connection",
    "authorization", "user-agent", "http-referer", "x-title",
}


@pytest.mark.parametrize("name", ["GeminiProvider", "OpenRouterProvider", "OllamaProvider"])
def test_openai_settings_in_the_environment_are_not_sent(local_server, bare_environment, monkeypatch, name):
    address, received = local_server()
    monkeypatch.setenv("OPENAI_ORG_ID", "org-private")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj-private")
    monkeypatch.setenv("OPENAI_ADMIN_KEY", "admin-private")
    monkeypatch.setenv("OPENAI_CUSTOM_HEADERS", "X-Secret: header-private\nAuthorization: Bearer token-private")
    kind = getattr(core.providers, name)
    if name == "OllamaProvider":
        monkeypatch.setenv("OLLAMA_URL", address)
        provider, key = kind(), "ollama"
    else:
        monkeypatch.setattr(kind, "base_url", f"{address}/v1")
        provider, key = kind("our-key"), "our-key"
    provider.call("m", "system", "text", "AAAA")
    headers = {k.lower(): v for k, v in received[0]["headers"].items()}
    assert "private" not in str(headers)
    assert set(headers) <= OUR_HEADERS
    assert headers["authorization"] == f"Bearer {key}"
    assert json.loads(received[0]["body"])["max_tokens"] == 16384


# ---------------------------------------------------------------------------
# A reply is read strictly, and only up to a size
# ---------------------------------------------------------------------------

BAD_TEXT = {
    # The second list would silently replace the first.
    "arrows twice": json.dumps(reading())[:-1] + ', "arrows": [{"from": "q0", "to": "q0", "symbols": ["0"]}]}',
    "key twice inside an arrow": json.dumps(reading()).replace('"to": "q0"', '"to": "q1", "to": "q0"', 1),
    "nested too deeply": "[" * 60_000 + "]" * 60_000,
    "too long": json.dumps(reading()) + " " * 100_000,
}


@pytest.mark.parametrize("content", BAD_TEXT.values(), ids=BAD_TEXT.keys())
@pytest.mark.parametrize("through", ["service", "provider"])
def test_a_reply_that_cannot_be_trusted_is_a_422(local_server, bare_environment, monkeypatch, content, through):
    if through == "service":
        address, _ = local_server(content=content)
        monkeypatch.setenv("OLLAMA_VISION_MODEL", "local-model")
        monkeypatch.setenv("OLLAMA_URL", address)
        response = read_with_settings()
    else:
        response = upload(Fake(content))
    assert response.status_code == 422
    assert response.json()["detail"]["problems"][0]["code"] == "unreadable"


# ---------------------------------------------------------------------------
# Names and symbols: only characters a student can see and tell apart
# ---------------------------------------------------------------------------

UNSEEN = {
    "element of": "\u2208",
    "empty set": "\u2205",
    "zero width space": "\u200b",
    "lone surrogate": "\ud800",
    "hangul filler": "\u3164",
    "greek omicron": "\u03bf",
    "control": "\x07",
}


@pytest.mark.parametrize("character", UNSEEN.values(), ids=UNSEEN.keys())
@pytest.mark.parametrize("through", ["reading", "confirm"])
def test_an_unseen_or_lookalike_character_is_refused(character, through):
    hidden = f"q0{character}"
    if through == "reading":
        symbol = upload(Fake(reading(arrows=[arrow("q0", "q1", character)])))
        state = upload(Fake(reading(states=["q0", "q1", hidden])))
        named = upload(Fake(reading(accept_states=[hidden])))
    else:
        symbol = confirm_raw(machine(alphabet=["0", "1", character]))
        state = confirm_raw(machine(states=["q0", "q1", hidden]))
        named = confirm_raw(machine(start_state=hidden))
    for response, code in ((symbol, "bad_symbol"), (state, "bad_state_name"), (named, "unknown_state")):
        assert response.status_code == 422, response.text
        assert code in [p["code"] for p in response.json()["detail"]["problems"]]


def confirm_raw(dfa):
    """As confirm(), but a lone surrogate can only travel as a JSON escape."""
    return TestClient(api.app).post(
        "/reverse-engineer/confirm",
        content=json.dumps({"dfa": dfa}),
        headers={"Content-Type": "application/json"},
    )


@pytest.mark.parametrize("label", ["\U0001d700", "\u03f5", "\uff45\uff50\uff53"])
def test_other_spellings_of_epsilon_are_seen_as_epsilon(label):
    response = upload(Fake(reading(arrows=[arrow("q0", "q1", label)])))
    assert response.json()["detail"]["problems"][0]["code"] == "epsilon_arrow"


def test_compatibility_spellings_are_read_as_the_plain_characters():
    # Fullwidth digits and comma, and a subscript in a state name.
    seen = reading(
        states=["q\u2080"], start_states=["q0"], accept_states=["q\u2080"],
        arrows=[arrow("q0", "q\u2080", "\uff10\uff0c\uff11")],
    )
    dfa = upload(Fake(seen)).json()["dfa"]
    assert dfa["states"] == ["q0"] and dfa["transitions"] == {"q0": {"0": "q0", "1": "q0"}}


# ---------------------------------------------------------------------------
# The accuracy script: a gap the picture has too warns nobody
# ---------------------------------------------------------------------------

PARTIAL = {**TRUTH, "dfa": machine(transitions={"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0"}})}
PARTIAL_ARROWS = [arrow("q0", "q0", "0"), arrow("q0", "q1", "1"), arrow("q1", "q0", "0")]


@pytest.mark.parametrize("answer,reply,outcome", [
    (PARTIAL, reading(arrows=PARTIAL_ARROWS), "exact"),
    (PARTIAL, reading(arrows=PARTIAL_ARROWS, accept_states=["q0"]), "silently wrong"),
    (PARTIAL, reading(arrows=PARTIAL_ARROWS[:2]), "wrong, gaps listed"),
    (PARTIAL, reading(), "silently wrong"),  # an arrow that is not in the picture
    (SHOULD_REFUSE, reading(arrows=PARTIAL_ARROWS), "silently wrong"),
])
def test_only_a_gap_the_picture_lacks_counts_as_flagged(evaluate, tmp_path, answer, reply, outcome):
    case(tmp_path, "one", answer)
    results = evaluate.run(evaluate.load_cases(tmp_path), VisionAgent(providers=[Fake(reply)]), runs=1)
    assert [r["outcome"] for r in results] == [outcome]


RENAMED = reading(
    states=["A", "B"], start_states=["A"], accept_states=["B"],
    arrows=[arrow("A", "A", "0"), arrow("A", "B", "1"), arrow("B", "A", "0"), arrow("B", "B", "1")],
)


@pytest.mark.parametrize("answer,reply,same", [
    (TRUTH, reading(), "yes"),
    (TRUTH, RENAMED, "yes"),  # not exact, but the same strings
    (TRUTH, WRONG_ACCEPT, "no"),
    (TRUTH, GAP, "no"),  # a missing arrow rejects
    (TRUTH, reading(states=["q0"], accept_states=[], arrows=[arrow("q0", "q0", "a")]), "not measured"),
    (TRUTH, reading(start_states=[]), None),  # no machine, so there is no pair
    (SHOULD_REFUSE, reading(), None),  # no right machine to compare with
])
def test_the_language_of_a_reading_is_compared_with_the_answer(evaluate, tmp_path, answer, reply, same):
    case(tmp_path, "one", answer)
    results = evaluate.run(evaluate.load_cases(tmp_path), VisionAgent(providers=[Fake(reply)]), runs=1)
    assert [r["same_language"] for r in results] == [same]


def test_a_pair_that_cannot_be_compared_is_never_the_same(evaluate, tmp_path):
    case(tmp_path, "one", TRUTH)
    with patch.object(evaluate, "find_difference", side_effect=TooLarge("too large")):
        results = evaluate.run(evaluate.load_cases(tmp_path), VisionAgent(providers=[Fake(reading())]), runs=2)
    assert [r["same_language"] for r in results] == ["not measured"] * 2
    assert "same language: 0 of 0 machines compared, 2 not measured" in evaluate.report(results)

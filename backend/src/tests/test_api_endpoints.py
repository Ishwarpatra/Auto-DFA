"""
api.py end to end, with the real parser, builders and validator, and the paths
that only run when something goes wrong (roadmap R2).

test_api.py and test_api_security.py cover authentication and limits with a
mocked system.
"""
import importlib.util
import random
import re
import runpy
import string
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, ValidationError

import api
import reference
from core.limits import PromptError
from core.models import DFA, LogicSpec
from core.repair import LLMConnectionError


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    api.limiter.reset()
    yield
    api.limiter.reset()


@pytest.fixture(autouse=True)
def no_key_and_no_disk_cache():
    with patch("api.API_KEY", None), patch("diskcache.Cache") as cache_class:
        cache_class.return_value.get.return_value = None
        yield


@pytest.fixture
def client():
    """The application with its real DFAGeneratorSystem."""
    with TestClient(api.app, raise_server_exceptions=False) as c:
        yield c


# ---------------------------------------------------------------------------
# A request all the way through
# ---------------------------------------------------------------------------

END_TO_END = [
    ("ends with 01", "01", lambda s: s.endswith("01")),
    ("does not contain 110", "01", lambda s: "110" not in s),
    ("even number of 1s and length at most 4", "01", lambda s: s.count("1") % 2 == 0 and len(s) <= 4),
    ("binary numbers not divisible by 3", "01", lambda s: (int(s, 2) if s else 0) % 3 != 0),
    ("over {a,b,c}, starts with 'ab' or contains 'cc'", "abc", lambda s: s.startswith("ab") or "cc" in s),
]


def assert_answers(dfa, alphabet, predicate):
    assert sorted(dfa.alphabet) == sorted(alphabet)
    for word in reference.words(alphabet, 8 if len(alphabet) == 2 else 6):
        assert reference.run(dfa, word) == predicate(word), f"wrong on {word!r}"


@pytest.mark.parametrize("prompt,alphabet,predicate", END_TO_END, ids=[c[0] for c in END_TO_END])
def test_generate(client, prompt, alphabet, predicate):
    body = client.post("/generate", json={"prompt": prompt}).json()
    assert body["valid"] is True, body
    assert_answers(DFA(**body["dfa"]), alphabet, predicate)


@pytest.mark.parametrize("prompt,alphabet,predicate", END_TO_END, ids=[c[0] for c in END_TO_END])
def test_json_export(client, prompt, alphabet, predicate):
    response = client.post("/export/json", json={"prompt": prompt})
    assert response.status_code == 200
    assert "dfa_export.json" in response.headers["content-disposition"]
    assert_answers(DFA(**response.json()["dfa"]), alphabet, predicate)


def read_dot(text):
    """The DFA drawn by the DOT export."""
    start = re.search(r'__start__ -> "([^"]+)";', text)[1]
    accept = re.findall(r'^\s*"([^"]+)" \[shape=doublecircle\];', text, re.M)
    transitions, alphabet = {}, set()
    for source, target, label in re.findall(r'^\s*"([^"]+)" -> "([^"]+)" \[label="([^"]*)"\];', text, re.M):
        for symbol in label.split(","):
            transitions.setdefault(source, {})[symbol] = target
            alphabet.add(symbol)
    states = sorted({start, *accept, *transitions, *(t for row in transitions.values() for t in row.values())})
    return DFA(states=states, alphabet=sorted(alphabet), transitions=transitions, start_state=start,
               accept_states=accept)


@pytest.mark.parametrize("prompt,alphabet,predicate", END_TO_END, ids=[c[0] for c in END_TO_END])
def test_dot_export(client, prompt, alphabet, predicate):
    response = client.post("/export/dot", json={"prompt": prompt})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/vnd.graphviz")
    assert_answers(read_dot(response.text), alphabet, predicate)


@pytest.mark.parametrize("path", ["/generate", "/export/json", "/export/dot"])
@pytest.mark.parametrize("prompt", ["equal number of 0s and 1s", "palindromes", "something nice"])
def test_a_request_that_cannot_be_answered_gets_a_reason_and_no_dfa(client, path, prompt):
    response = client.post(path, json={"prompt": prompt})
    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["error_type"] == "ValidationError" and detail["error"]
    assert "transitions" not in response.text


def test_a_prompt_that_is_not_text_is_refused(client):
    response = client.post("/generate", json={"prompt": 5})
    assert response.status_code == 422
    assert "string" in response.json()["detail"][0]["msg"].lower()


def test_generate_does_not_call_a_dropped_only_valid(client):
    response = client.post("/generate", json={"prompt": "only contains 1s"})
    if response.status_code == 400:
        return
    body = response.json()
    assert body["valid"] is not True or not reference.run(DFA(**body["dfa"]), "01"), \
        "a DFA that accepts '01' is reported as valid for 'only contains 1s'"


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="B09 (open): a broken character in a prompt ends in a server error, not a 400")
@pytest.mark.parametrize("path", ["/generate", "/export/json", "/export/dot"])
def test_a_broken_character_is_refused_cleanly(client, path):
    response = client.post(path, content=b'{"prompt": "ends with 1 \\ud800"}',
                           headers={"Content-Type": "application/json"})
    assert response.status_code == 400, response.status_code


# ---------------------------------------------------------------------------
# /oracle/verify
# ---------------------------------------------------------------------------

def number(word, alphabet):
    value = 0
    for symbol in word:
        value = value * len(alphabet) + sorted(alphabet).index(symbol)
    return value


ORACLE_REFERENCE = {
    "STARTS_WITH": lambda s, p, a: s.startswith(p),
    "NOT_STARTS_WITH": lambda s, p, a: not s.startswith(p),
    "ENDS_WITH": lambda s, p, a: s.endswith(p),
    "NOT_ENDS_WITH": lambda s, p, a: not s.endswith(p),
    "CONTAINS": lambda s, p, a: p in s,
    "NOT_CONTAINS": lambda s, p, a: p not in s,
    "EXACT_LENGTH": lambda s, p, a: len(s) == int(p),
    "DIVISIBLE_BY": lambda s, p, a: number(s, a) % int(p) == 0,
    "EVEN_COUNT": lambda s, p, a: s.count(p) % 2 == 0,
    "ODD_COUNT": lambda s, p, a: s.count(p) % 2 == 1,
    "NO_CONSECUTIVE": lambda s, p, a: p + p not in s,
}


@pytest.mark.parametrize("op_type", ORACLE_REFERENCE)
def test_oracle_verdicts_and_examples_match_the_reference(client, op_type):
    """Alphabets are given in their usual, sorted order; see below for other orders."""
    holds = ORACLE_REFERENCE[op_type]
    rng = random.Random(op_type)
    random.seed(1)  # the examples are drawn with the module's own generator
    for _ in range(8):
        alphabet = rng.choice([["0", "1"], ["a", "b"], ["0", "1", "2"]])
        if op_type in ("EXACT_LENGTH", "DIVISIBLE_BY"):
            pattern = str(rng.randint(1, 6))
        elif op_type in ("EVEN_COUNT", "ODD_COUNT"):
            pattern = rng.choice(alphabet)
        else:
            pattern = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 3)))
        strings = ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 8))) for _ in range(40)]
        api.limiter.reset()
        body = client.post("/oracle/verify", json={
            "op_type": op_type.lower(), "pattern": pattern, "alphabet": alphabet, "test_strings": strings,
        }).json()

        assert body["op_type"] == op_type
        expected = [{"string": s, "satisfies": holds(s, pattern, alphabet)} for s in strings]
        assert body["test_results"] == expected, (pattern, alphabet)
        for word in body["oracle_accept_examples"]:
            assert set(word) <= set(alphabet) and holds(word, pattern, alphabet), (word, pattern, alphabet)
        for word in body["oracle_reject_examples"]:
            assert set(word) <= set(alphabet) and not holds(word, pattern, alphabet), (word, pattern, alphabet)


def test_oracle_refuses_an_unknown_condition(client):
    response = client.post("/oracle/verify", json={"op_type": "PALINDROME", "pattern": "1"})
    assert response.status_code == 422
    assert "Invalid op_type" in response.json()["detail"][0]["msg"]


def test_oracle_matches_nothing_for_a_length_that_is_not_a_number(client):
    body = client.post("/oracle/verify", json={
        "op_type": "EXACT_LENGTH", "pattern": "three", "test_strings": ["000"],
    }).json()
    assert body["test_results"] == [{"string": "000", "satisfies": False}]
    assert body["oracle_accept_examples"] == []


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="B11 (open): the oracle reads digits by their position in the request's alphabet list")
def test_oracle_divisibility_does_not_depend_on_the_order_of_the_alphabet(client):
    body = client.post("/oracle/verify", json={
        "op_type": "DIVISIBLE_BY", "pattern": "3", "alphabet": ["2", "1", "0"], "test_strings": ["2", "10"],
    }).json()
    # 2 is two, and ternary "10" is three
    assert [r["satisfies"] for r in body["test_results"]] == [False, True]


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="B11 (open): for a one-symbol alphabet the oracle's examples are strings over {0,1}")
def test_oracle_examples_stay_inside_a_one_symbol_alphabet(client):
    body = client.post("/oracle/verify", json={"op_type": "CONTAINS", "pattern": "a", "alphabet": ["a"]}).json()
    examples = body["oracle_accept_examples"] + body["oracle_reject_examples"]
    assert all(set(word) <= {"a"} for word in examples), examples
    assert body["oracle_accept_examples"]


# ---------------------------------------------------------------------------
# When something fails
# ---------------------------------------------------------------------------

def client_with(system):
    return patch("api.DFAGeneratorSystem", return_value=system)


def test_a_system_that_cannot_start_answers_503(caplog):
    with patch("api.DFAGeneratorSystem", side_effect=RuntimeError("no cache directory")):
        with TestClient(api.app) as c:
            assert c.get("/health").json()["status"] == "degraded"
            response = c.post("/generate", json={"prompt": "ends with 1"})
    assert response.status_code == 503
    assert response.json()["detail"]["error_type"] == "ServiceUnavailable"
    assert "Failed to initialize system" in caplog.text


def test_a_failing_shutdown_is_only_logged(caplog):
    system = MagicMock()
    system.close.side_effect = OSError("disk gone")
    with client_with(system), TestClient(api.app):
        pass
    assert "Error during system shutdown: disk gone" in caplog.text
    assert api.app.state.system is None


def pydantic_error():
    class Model(BaseModel):
        number: int

    try:
        Model(number="secret internal value")
    except ValidationError as error:
        return error


# (where it happens, what is raised, path, status, error_type)
FAILURES = [
    ("validate", LLMConnectionError("no model"), "/generate", 503, "ServiceUnavailable"),
    ("validate", pydantic_error(), "/generate", 400, "ValidationError"),
    ("validate", ConnectionError("refused"), "/generate", 503, "ConnectionError"),
    ("validate", RuntimeError("secret internal value"), "/generate", 500, "RuntimeError"),
    ("design", LLMConnectionError("no model"), "/generate", 503, "ServiceUnavailable"),
    ("analyze", LLMConnectionError("no model"), "/export/json", 503, "ServiceUnavailable"),
    ("analyze", LLMConnectionError("no model"), "/export/dot", 503, "ServiceUnavailable"),
    ("validate", RuntimeError("secret internal value"), "/export/json", 500, "RuntimeError"),
    ("validate", RuntimeError("secret internal value"), "/export/dot", 500, "RuntimeError"),
]


@pytest.mark.parametrize("stage,error,path,status,error_type", FAILURES)
def test_a_failure_gives_the_right_status_and_no_internal_text(stage, error, path, status, error_type):
    system = MagicMock()
    system.analyst.analyze.return_value = MagicMock(logic_type="ENDS_WITH", target="1")
    system.architect.design.return_value = MagicMock(states=["q"])
    target = {"analyze": system.analyst.analyze, "design": system.architect.design,
              "validate": system.validator.validate}[stage]
    target.side_effect = error
    with client_with(system), TestClient(api.app) as c:
        response = c.post(path, json={"prompt": "ends with 1"})
    assert response.status_code == status
    assert response.json()["detail"]["error_type"] == error_type
    assert "secret internal value" not in response.text


@pytest.fixture
def upload():
    def post(content=b"image", content_type="image/png", error=None):
        with client_with(MagicMock()), patch("api.VisionAgent") as agent, TestClient(api.app) as c:
            agent.return_value.process_image.side_effect = error
            return c.post("/reverse-engineer", files={"file": ("d.png", content, content_type)})

    return post


@pytest.mark.parametrize("options,status,error_type", [
    ({"content_type": "text/plain"}, 400, "InvalidFileType"),
    ({"content": b""}, 400, "EmptyFile"),
    ({"content": b"x" * (api.MAX_IMAGE_SIZE_BYTES + 1)}, 413, "PayloadTooLarge"),
    ({"error": ValueError("not a state diagram")}, 422, "DFAValidationError"),
    ({"error": RuntimeError("secret internal value")}, 500, "RuntimeError"),
], ids=["wrong type", "empty", "too large", "unreadable", "crash"])
def test_an_upload_that_cannot_be_read(upload, options, status, error_type):
    response = upload(**options)
    assert response.status_code == status
    assert response.json()["detail"]["error_type"] == error_type
    assert "secret internal value" not in response.text


def test_development_mode_allows_any_origin_without_credentials(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    spec = importlib.util.spec_from_file_location("api_in_development", api.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    cors = next(m for m in module.app.user_middleware if m.cls.__name__ == "CORSMiddleware")
    assert cors.kwargs["allow_origins"] == ["*"]
    assert cors.kwargs["allow_credentials"] is False


def test_running_the_file_starts_the_server_on_the_configured_address(monkeypatch):
    monkeypatch.setenv("API_HOST", "127.0.0.1")
    monkeypatch.setenv("API_PORT", "8040")
    with patch("uvicorn.run") as serve:
        runpy.run_path(api.__file__, run_name="__main__")
    assert serve.call_args.kwargs == {"host": "127.0.0.1", "port": 8040}


# ---------------------------------------------------------------------------
# What must never get through
# ---------------------------------------------------------------------------

def test_generate_does_not_mark_a_rejected_dfa_valid(client):
    rejected = (False, "'1' should be accepted.")
    with patch.object(api.app.state.system.validator, "validate", return_value=rejected):
        body = client.post("/generate", json={"prompt": "ends with 1"}).json()
    assert body["valid"] is False
    assert body["message"] == "'1' should be accepted."


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong-key"}], ids=["no key", "wrong key"])
@pytest.mark.parametrize("path,request_body", [
    ("/export/json", {"json": {"prompt": "ends with 1"}}),
    ("/export/dot", {"json": {"prompt": "ends with 1"}}),
    ("/reverse-engineer", {"files": {"file": ("d.png", b"png", "image/png")}}),
], ids=["export json", "export dot", "reverse engineer"])
def test_refused_without_the_right_key(path, request_body, headers):
    system = MagicMock()
    with patch("api.API_KEY", "test-secret-key"), client_with(system), patch("api.VisionAgent") as vision, \
            TestClient(api.app, raise_server_exceptions=False) as c:
        response = c.post(path, headers=headers, **request_body)
    assert response.status_code == 401
    assert response.json()["detail"]["error_type"] == "AuthenticationError"
    system.analyst.analyze.assert_not_called()
    vision.assert_not_called()


# The numbers are written out, so that moving the limit fails these.
THIRTY_SIX = string.ascii_lowercase + string.digits


def test_36_symbols_are_accepted_and_37_refused(client):
    def ask(symbols):
        return client.post("/generate", json={"prompt": "over {%s}, contains a" % ",".join(symbols)})

    assert ask(THIRTY_SIX).json()["valid"] is True
    refused = ask(THIRTY_SIX + "A")
    assert refused.status_code == 400
    assert "more than 36 symbols" in refused.json()["detail"]["error"]


def test_the_builders_refuse_37_symbols_whoever_asks(client):
    """The second check, for conditions that did not come from the prompt parser."""
    spec = LogicSpec(logic_type="CONTAINS", target="a", alphabet=list(THIRTY_SIX + "A"))
    with pytest.raises(PromptError, match="more than 36 symbols"):
        api.app.state.system.architect.design(spec)

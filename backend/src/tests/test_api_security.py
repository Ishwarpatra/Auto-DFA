"""
API security tests: authentication, request limits, rate limiting and time limits.
"""

import asyncio
import importlib.util
import json
import os
import threading
from unittest.mock import DEFAULT, MagicMock, patch

import fastapi.routing
import httpx
import pytest
from limits import parse as parse_limit
from fastapi.testclient import TestClient

import api
from api import app
from core.models import DFA
from web import limits, security, work
from web.routers.oracle import OracleRequest

KEY = "test-secret-key"
AUTH = {"X-API-Key": KEY}


def _mock_system():
    system = MagicMock()
    spec = MagicMock()
    spec.logic_type = "ENDS_WITH"
    spec.target = "1"
    spec.model_dump.return_value = {"logic_type": "ENDS_WITH", "target": "1"}
    dfa = MagicMock()
    dfa.states = ["q0", "q1"]
    dfa.model_dump.return_value = {
        "states": ["q0", "q1"],
        "alphabet": ["0", "1"],
        "start_state": "q0",
        "accept_states": ["q1"],
        "transitions": {"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0", "1": "q1"}},
    }
    system.analyst.analyze.return_value = spec
    system.architect.design.return_value = dfa
    system.validator.validate.return_value = (True, None)
    return system


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    api.limiter.reset()
    yield
    api.limiter.reset()


@pytest.fixture
def system():
    return _mock_system()


@pytest.fixture
def client(system):
    # The lifespan builds app.state.system, so the mock has to replace the class.
    with patch("api.DFAGeneratorSystem", return_value=system):
        with TestClient(app) as c:
            yield c


def _oracle(**overrides):
    body = {"op_type": "CONTAINS", "pattern": "01", "test_strings": ["001", "11"]}
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# B03: /oracle/verify authentication and limits
# ---------------------------------------------------------------------------

class TestOracleAuthentication:
    @pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
    def test_refused_without_the_key(self, client, headers):
        with patch("web.security.API_KEY", KEY):
            response = client.post("/oracle/verify", json=_oracle(), headers=headers)
        assert response.status_code == 401

    def test_accepted_with_the_key(self, client):
        with patch("web.security.API_KEY", KEY):
            response = client.post("/oracle/verify", json=_oracle(), headers=AUTH)
        assert response.status_code == 200
        assert [r["satisfies"] for r in response.json()["test_results"]] == [True, False]


class TestOracleLimits:
    @pytest.mark.parametrize("overrides", [
        {"test_strings": ["0"] * 501},
        {"test_strings": ["0" * 101]},
        {"pattern": "0" * 51},
        {"alphabet": [chr(ord("a") + i % 26) for i in range(37)]},
        {"alphabet": ["0", "1" * 1000]},
        {"alphabet": []},
        {"op_type": "X" * 1000},
        # The oracle builds strings of this length, so the number itself is a size.
        {"op_type": "EXACT_LENGTH", "pattern": "2000000"},
        {"op_type": "exact_length", "pattern": " 2_000_000 "},
    ])
    def test_oversized_field_refused(self, client, overrides):
        response = client.post("/oracle/verify", json=_oracle(**overrides))
        assert response.status_code == 422

    def test_largest_allowed_request_accepted(self, client):
        body = _oracle(test_strings=["0" * 100] * 500)
        response = client.post("/oracle/verify", json=body)
        assert response.status_code == 200
        assert len(response.json()["test_results"]) == 500

    def test_largest_allowed_exact_length_accepted(self, client):
        response = client.post(
            "/oracle/verify", json=_oracle(op_type="EXACT_LENGTH", pattern="1000")
        )
        assert response.status_code == 200

    def test_validation_error_does_not_echo_the_request(self, client):
        response = client.post("/oracle/verify", json=_oracle(test_strings=["0"] * 501))
        assert response.status_code == 422
        assert len(response.content) < 1000
        assert response.json()["detail"][0]["loc"] == ["body", "test_strings"]

    def test_a_very_long_field_name_is_not_repeated_in_full(self, client):
        response = client.post("/machines/regex/to-nfa", json={"regex": "a", "x" * 50_000: 1})
        assert response.status_code == 422
        assert len(response.content) < 1000

    def test_many_bad_items_give_a_short_error_list(self, client):
        response = client.post("/oracle/verify", json=_oracle(test_strings=[1] * 400))
        assert response.status_code == 422
        assert len(response.json()["detail"]) <= 5


# ---------------------------------------------------------------------------
# Request body size
# ---------------------------------------------------------------------------

class TestBodySizeLimit:
    @pytest.mark.parametrize("path, size", [
        ("/generate", 70_000),
        ("/export/json", 70_000),
        ("/export/dot", 70_000),
        # The oracle's limit is higher: its largest legal request is bigger.
        ("/oracle/verify", 700_000),
    ])
    def test_oversized_json_body_refused(self, client, system, path, size):
        response = client.post(path, json={"prompt": "a" * size})
        assert response.status_code == 413
        assert response.json()["detail"]["error_type"] == "PayloadTooLarge"
        system.analyst.analyze.assert_not_called()

    def test_200000_test_strings_refused(self, client):
        response = client.post("/oracle/verify", json=_oracle(test_strings=["0"] * 200_000))
        assert response.status_code == 413

    def test_oversized_body_without_content_length_refused(self, client, system):
        def chunks():
            yield b'{"prompt": "'
            for _ in range(20):
                yield b"a" * 8_000
            yield b'"}'

        response = client.post(
            "/generate", content=chunks(), headers={"Content-Type": "application/json"}
        )
        assert response.status_code == 413
        system.analyst.analyze.assert_not_called()

    def test_oversized_upload_refused_before_authentication_reads_it(self, client):
        too_big = b"x" * (limits.MAX_IMAGE_SIZE_BYTES + 200_000)
        with patch("web.security.API_KEY", KEY):
            response = client.post(
                "/reverse-engineer", files={"file": ("d.png", too_big, "image/png")}
            )
        assert response.status_code == 413

    def test_upload_over_the_json_limit_is_still_allowed(self, client):
        with patch("web.routers.reverse.VisionAgent") as vision:
            vision.return_value.process_image.side_effect = ValueError("unreadable")
            response = client.post(
                "/reverse-engineer",
                files={"file": ("d.png", b"\x89PNG\r\n\x1a\n" + b"x" * 500_000, "image/png")},
            )
        assert response.status_code == 422

    def test_refusal_carries_cors_headers(self, client):
        response = client.post(
            "/generate",
            json={"prompt": "a" * 70_000},
            headers={"Origin": "http://localhost:5173"},
        )
        assert response.status_code == 413
        assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


# ---------------------------------------------------------------------------
# B07: constant-time key comparison
# ---------------------------------------------------------------------------

class TestKeyComparison:
    def test_key_is_compared_in_constant_time(self, client):
        with patch("web.security.API_KEY", KEY), \
                patch("hmac.compare_digest", return_value=False) as compare:
            response = client.post("/generate", json={"prompt": "ends with 1"}, headers=AUTH)
        compare.assert_called_once_with(KEY.encode(), KEY.encode())
        assert response.status_code == 401

    def test_non_ascii_header_is_refused_not_crashed(self, client):
        with patch("web.security.API_KEY", KEY):
            response = client.post(
                "/generate",
                json={"prompt": "ends with 1"},
                headers={"X-API-Key": "cl\u00e9".encode("latin-1")},
            )
        assert response.status_code == 401

    def test_non_ascii_key_sent_as_latin_1_still_matches(self, system):
        # httpx.ASGITransport hands the header bytes over as they are;
        # TestClient re-encodes them as UTF-8.
        app.state.system = system
        sent = "cl\u00e9".encode("latin-1")

        async def scenario():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
                return await c.post(
                    "/generate", json={"prompt": "ends with 1"}, headers={"X-API-Key": sent}
                )

        with patch("web.security.API_KEY", "cl\u00e9"):
            response = asyncio.run(scenario())
        assert sent in [value for _, value in response.request.headers.raw]
        assert response.status_code == 200


# ---------------------------------------------------------------------------
# B04: the server says clearly whether authentication is on
# ---------------------------------------------------------------------------

def _import_security_with(env):
    """Run web/security.py again under a different environment, without touching the real one."""
    spec = importlib.util.spec_from_file_location("security_env_copy", security.__file__)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, env):
        spec.loader.exec_module(module)
    return module


class TestAuthConfiguration:
    @pytest.mark.parametrize("blank", ["", "   "])
    @pytest.mark.parametrize("headers", [{}, {"X-API-Key": ""}, {"X-API-Key": "x"}])
    def test_blank_api_key_keeps_authentication_on(self, client, blank, headers):
        # A key that is set but blank is a configuration mistake: refuse everyone,
        # including a client that sends an empty header to match it.
        configured = _import_security_with({"API_KEY": blank}).API_KEY
        assert configured == blank
        with patch("web.security.API_KEY", configured):
            response = client.post("/generate", json={"prompt": "a"}, headers=headers)
        assert response.status_code == 401

    def test_startup_warns_about_a_blank_key(self, system, caplog):
        with patch("web.security.API_KEY", ""), patch("api.DFAGeneratorSystem", return_value=system):
            with TestClient(app):
                pass
        assert "set but blank" in caplog.text

    def test_startup_warns_when_authentication_is_off(self, system, caplog):
        with patch("web.security.API_KEY", None), patch("api.DFAGeneratorSystem", return_value=system):
            with TestClient(app):
                pass
        assert any(
            r.levelname == "WARNING" and "authentication is OFF" in r.getMessage()
            for r in caplog.records
        )

    def test_no_warning_when_a_key_is_set(self, system, caplog):
        with patch("web.security.API_KEY", KEY), patch("api.DFAGeneratorSystem", return_value=system):
            with TestClient(app):
                pass
        assert "authentication is OFF" not in caplog.text


# ---------------------------------------------------------------------------
# B05: rate limits follow the real client address behind the proxy
# ---------------------------------------------------------------------------

PROXY = "172.28.0.10"


@pytest.fixture
def connect(system):
    """Return a factory of clients that connect from a given address."""
    opened = []

    def _connect(peer):
        app.state.system = system
        c = TestClient(app, client=(peer, 50000))
        opened.append(c)
        return c

    yield _connect
    for c in opened:
        c.close()


def _generate_until_limited(client, headers):
    """Use up the 10/minute budget of /generate and return the next status."""
    for _ in range(10):
        assert client.post("/generate", json={"prompt": "x"}, headers=headers).status_code == 200
    return client.post("/generate", json={"prompt": "x"}, headers=headers).status_code


class TestRateLimitClientAddress:
    @pytest.fixture(autouse=True)
    def trust_the_proxy(self):
        with patch.dict(os.environ, {"TRUSTED_PROXY_IPS": PROXY}):
            trusted = _import_security_with({}).TRUSTED_PROXIES
        with patch("web.security.TRUSTED_PROXIES", trusted):
            yield

    def test_users_behind_the_proxy_have_separate_limits(self, connect):
        proxy = connect(PROXY)
        assert _generate_until_limited(proxy, {"X-Real-IP": "203.0.113.1"}) == 429
        other = proxy.post(
            "/generate", json={"prompt": "x"}, headers={"X-Real-IP": "203.0.113.2"}
        )
        assert other.status_code == 200

    @pytest.mark.parametrize("header", ["X-Real-IP", "X-Forwarded-For"])
    def test_a_direct_client_cannot_choose_its_address(self, connect, header):
        direct = connect("198.51.100.7")
        assert _generate_until_limited(direct, {header: "203.0.113.1"}) == 429
        rotated = direct.post("/generate", json={"prompt": "x"}, headers={header: "203.0.113.2"})
        assert rotated.status_code == 429

    def test_forwarded_for_from_the_proxy_is_not_used(self, connect):
        # nginx appends to X-Forwarded-For, so its first entries are the client's own.
        proxy = connect(PROXY)
        assert _generate_until_limited(proxy, {"X-Forwarded-For": "203.0.113.1"}) == 429
        rotated = proxy.post(
            "/generate", json={"prompt": "x"}, headers={"X-Forwarded-For": "203.0.113.2"}
        )
        assert rotated.status_code == 429

    def test_junk_real_ip_falls_back_to_the_proxy_address(self, connect):
        proxy = connect(PROXY)
        assert _generate_until_limited(proxy, {"X-Real-IP": "not-an-address"}) == 429
        rotated = proxy.post("/generate", json={"prompt": "x"}, headers={"X-Real-IP": "junk"})
        assert rotated.status_code == 429


class TestTrustedProxyConfiguration:
    def test_nothing_is_trusted_by_default(self):
        assert _import_security_with({"TRUSTED_PROXY_IPS": ""}).TRUSTED_PROXIES == []

    def test_addresses_and_networks_are_accepted(self):
        module = _import_security_with({"TRUSTED_PROXY_IPS": " 172.28.0.10, 10.0.0.0/8 "})
        assert [str(n) for n in module.TRUSTED_PROXIES] == ["172.28.0.10/32", "10.0.0.0/8"]

    def test_a_typo_stops_startup(self):
        with pytest.raises(ValueError):
            _import_security_with({"TRUSTED_PROXY_IPS": "frontend"})


# ---------------------------------------------------------------------------
# B02: slow work runs off the event loop, with a time limit and a bounded backlog
# ---------------------------------------------------------------------------

PROMPT_PATHS = ["/generate", "/export/json", "/export/dot"]
WORK_PATHS = PROMPT_PATHS + ["/oracle/verify", "/reverse-engineer"]


def _request_for(path):
    if path == "/oracle/verify":
        return {"json": _oracle()}
    if path == "/reverse-engineer":
        return {"files": {"file": ("d.png", b"\x89PNG\r\n\x1a\n", "image/png")}}
    return {"json": {"prompt": "ends with 1"}}


@pytest.fixture
def stalled(system):
    """Make the slow part of every work endpoint block until `release` is set."""
    release = threading.Event()

    def stall(*args, **kwargs):
        release.wait(2)
        return DEFAULT

    def stall_oracle(*args, **kwargs):
        release.wait(2)
        return True

    system.analyst.analyze.side_effect = stall
    with patch("web.routers.reverse.VisionAgent") as vision, \
            patch("core.oracle.check_condition", side_effect=stall_oracle):
        def stall_vision(*args):
            release.wait(2)
            raise ValueError("unreadable")

        vision.return_value.process_image.side_effect = stall_vision
        yield release
        release.set()


class TestSlowWorkDoesNotStallTheServer:
    @pytest.mark.parametrize("path", WORK_PATHS)
    def test_health_is_answered_while_work_is_running(self, system, stalled, path):
        app.state.system = system

        async def scenario():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
                work = asyncio.create_task(c.post(path, **_request_for(path)))
                await asyncio.sleep(0.1)
                health = await c.get("/health")
                still_working = not work.done()
                stalled.set()
                await work
                return health.status_code, still_working

        assert asyncio.run(scenario()) == (200, True)


class TestTimeLimit:
    @pytest.mark.parametrize("path", WORK_PATHS)
    def test_slow_work_is_answered_with_504(self, client, stalled, path):
        pool = "web.work.vision_pool" if path == "/reverse-engineer" else "web.work.compute_pool"
        with patch(pool, work.WorkPool(workers=1, max_pending=1, timeout=0.1)):
            response = client.post(path, **_request_for(path))
        assert response.status_code == 504
        assert response.json()["detail"]["error_type"] == "Timeout"

    def test_abandoned_work_still_counts_until_it_finishes(self, client, system, stalled):
        pool = work.WorkPool(workers=1, max_pending=1, timeout=0.1)
        with patch("web.work.compute_pool", pool):
            assert client.post("/generate", json={"prompt": "a"}).status_code == 504
            busy = client.post("/generate", json={"prompt": "a"})
            assert busy.status_code == 503
            assert busy.json()["detail"]["error_type"] == "ServerBusy"
            assert busy.headers["retry-after"]
            assert system.analyst.analyze.call_count == 1

            stalled.set()
            assert pool._slots.acquire(timeout=2), "slot was not freed"
            pool._slots.release()
            assert client.post("/generate", json={"prompt": "a"}).status_code == 200

    def test_queued_work_that_times_out_never_runs(self, client, system, stalled):
        pool = work.WorkPool(workers=1, max_pending=2, timeout=0.1)
        with patch("web.work.compute_pool", pool):
            statuses = [
                client.post("/generate", json={"prompt": "a"}).status_code for _ in range(3)
            ]
        assert statuses == [504, 504, 504]
        stalled.set()
        pool._executor.shutdown(wait=True)
        assert system.analyst.analyze.call_count == 1


def test_a_whole_class_can_wait_in_the_queue():
    release = threading.Event()

    async def scenario():
        jobs = [asyncio.create_task(work.compute_pool.run(release.wait, 5)) for _ in range(80)]
        await asyncio.sleep(0.1)
        release.set()
        return await asyncio.gather(*jobs, return_exceptions=True)

    assert asyncio.run(scenario()) == [True] * 80


class TestRejectedPrompts:
    """Contract with core/: a ValueError from analyze() or design() is the user's 400."""

    class NotUnderstood(ValueError):
        pass

    @pytest.mark.parametrize("path", PROMPT_PATHS)
    @pytest.mark.parametrize("stage", ["analyze", "design"])
    def test_value_error_becomes_400(self, client, system, path, stage):
        agent = system.analyst if stage == "analyze" else system.architect
        getattr(agent, stage).side_effect = self.NotUnderstood("I did not understand 'xyz'.")
        response = client.post(path, json={"prompt": "xyz"})
        assert response.status_code == 400
        detail = response.json()["detail"]
        assert detail["error"] == "I did not understand 'xyz'."
        assert detail["error_type"] == "ValidationError"
        assert detail["hint"]

    @pytest.mark.parametrize("path", PROMPT_PATHS)
    def test_internal_pydantic_text_is_not_shown(self, client, system, path):
        system.architect.design.side_effect = lambda spec: OracleRequest()
        response = client.post(path, json={"prompt": "xyz"})
        assert response.status_code == 400
        assert "OracleRequest" not in response.text


def test_largest_legal_oracle_request_is_not_refused_as_too_large(client):
    # Every field at its limit, in the longest JSON spelling: \ud83d\ude00 per character.
    symbol = "\U0001F600"
    body = {
        "op_type": "NOT_STARTS_WITH",
        "pattern": symbol * 50,
        "alphabet": [chr(ord(symbol) + i) for i in range(36)],
        "test_strings": [symbol * 100] * 500,
    }
    response = client.post(
        "/oracle/verify",
        content=json.dumps(body, indent=4),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert len(response.json()["test_results"]) == 500


# ---------------------------------------------------------------------------
# B02: serialising the answer is slow work too
# ---------------------------------------------------------------------------

class _SlowToSerialise(dict):
    """A DFA dump that takes a while to turn into JSON."""

    def __init__(self, data, release):
        super().__init__(data)
        self.release = release

    def items(self):
        self.release.wait(2)
        return super().items()


@pytest.fixture
def slow_dump(system):
    release = threading.Event()
    dfa = system.architect.design.return_value
    dfa.model_dump.return_value = _SlowToSerialise(dfa.model_dump.return_value, release)
    yield release
    release.set()


@pytest.fixture
def diagram_reader():
    """A vision agent that succeeds."""
    dfa = DFA(
        states=["q0"], alphabet=["0"], transitions={"q0": {"0": "q0"}},
        start_state="q0", accept_states=["q0"],
    )
    with patch("web.routers.reverse.VisionAgent") as vision:
        vision.return_value.process_image.return_value = dfa
        yield


class TestSerialisationStaysOffTheEventLoop:
    @pytest.mark.parametrize("path", WORK_PATHS)
    def test_fastapi_is_left_nothing_to_serialise(self, client, diagram_reader, path):
        with patch("fastapi.routing.serialize_response",
                   wraps=fastapi.routing.serialize_response) as on_loop:
            response = client.post(path, **_request_for(path))
        assert response.status_code == 200
        on_loop.assert_not_called()

    @pytest.mark.parametrize("path", ["/generate", "/export/json"])
    def test_health_is_answered_while_the_answer_is_serialised(self, system, slow_dump, path):
        app.state.system = system

        async def scenario():
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
                work = asyncio.create_task(c.post(path, **_request_for(path)))
                await asyncio.sleep(0.1)
                health = await c.get("/health")
                still_working = not work.done()
                slow_dump.set()
                await work
                return health.status_code, still_working

        assert asyncio.run(scenario()) == (200, True)

    @pytest.mark.parametrize("path", ["/generate", "/export/json"])
    def test_the_time_limit_covers_serialisation(self, client, slow_dump, path):
        with patch("web.work.compute_pool", work.WorkPool(workers=1, max_pending=1, timeout=0.1)):
            response = client.post(path, **_request_for(path))
        assert response.status_code == 504


def test_failure_after_the_time_limit_is_logged(client, system, caplog):
    release = threading.Event()

    def fail_late(prompt):
        release.wait(2)
        raise RuntimeError("cache exploded")

    system.analyst.analyze.side_effect = fail_late
    pool = work.WorkPool(workers=1, max_pending=1, timeout=0.1)
    with patch("web.work.compute_pool", pool):
        assert client.post("/generate", json={"prompt": "a"}).status_code == 504
    assert "cache exploded" not in caplog.text
    release.set()
    pool._executor.shutdown(wait=True)
    assert "cache exploded" in caplog.text


# ---------------------------------------------------------------------------
# No unchecked answer may be marked valid or exported
# ---------------------------------------------------------------------------

def test_a_diagram_reading_is_never_marked_valid(client, diagram_reader):
    data = client.post("/reverse-engineer", **_request_for("/reverse-engineer")).json()
    assert data["success"] is True
    assert data["valid"] is False
    assert "not compared with the image" in data["message"]
    assert data["dfa"]["states"] == ["q0"]


@pytest.mark.parametrize("path", ["/export/json", "/export/dot"])
def test_a_rejected_dfa_is_not_exported(client, system, path):
    system.validator.validate.return_value = (False, "'1' should be accepted.")
    response = client.post(path, json={"prompt": "ends with 1"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["error_type"] == "DFAValidationError"
    assert "'1' should be accepted." in detail["hint"]
    assert "content-disposition" not in response.headers
    assert "transitions" not in response.text and "digraph" not in response.text
    system.validator.validate.assert_called_once()


@pytest.mark.parametrize("path", ["/export/json", "/export/dot"])
@pytest.mark.parametrize("stage", ["analyze", "design"])
def test_export_refuses_a_prompt_exactly_as_generate_does(client, system, path, stage):
    agent = system.analyst if stage == "analyze" else system.architect
    getattr(agent, stage).side_effect = ValueError("I only understood 'even number of 1s'.")
    generated = client.post("/generate", json={"prompt": "xyz"})
    exported = client.post(path, json={"prompt": "xyz"})
    assert generated.status_code == 400
    assert (exported.status_code, exported.json()) == (generated.status_code, generated.json())


# ---------------------------------------------------------------------------
# B09: a caller is refused before the request body is read
# ---------------------------------------------------------------------------

def _refusal(path, headers=(), method="POST"):
    """The status the app answers with when reading the body is made to fail."""
    sent = []

    async def receive():
        raise AssertionError("the body was read")

    async def send(message):
        sent.append(message)

    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": b"", "root_path": "",
             "headers": [(b"host", b"test"), *headers], "client": ("192.0.2.7", 1000), "server": ("test", 80)}
    asyncio.run(api.app(scope, receive, send))
    return sent[0]["status"]


def test_a_wrong_key_is_refused_without_reading_the_body(monkeypatch):
    api.limiter.reset()
    monkeypatch.setattr(security, "API_KEY", "right-key")
    assert _refusal("/generate") == 401
    assert _refusal("/reverse-engineer", [(b"x-api-key", b"wrong")]) == 401


def test_repeated_wrong_keys_get_429_and_the_right_key_still_works(monkeypatch):
    api.limiter.reset()
    monkeypatch.setattr(security, "API_KEY", "right-key")
    client = TestClient(api.app)
    wrong = [client.post("/machines/nfa/run", json={}, headers={"X-API-Key": "no"}).status_code for _ in range(32)]
    assert wrong[:30] == [401] * 30 and wrong[30:] == [429, 429]
    assert client.post("/machines/nfa/run", json={}, headers={"X-API-Key": "right-key"}).status_code == 422
    api.limiter.reset()


def test_requests_that_are_rejected_still_count_against_the_caller(monkeypatch):
    api.limiter.reset()
    monkeypatch.setattr(security, "API_KEY", None)
    monkeypatch.setattr(security, "ALL_POSTS", parse_limit("3/minute"))
    client = TestClient(api.app)
    assert [client.post("/generate", json={}).status_code for _ in range(3)] == [422] * 3
    refused = client.post("/generate", json={})
    assert refused.status_code == 429 and refused.headers["retry-after"] == "60"
    assert client.get("/health").status_code == 200  # reading is not counted
    api.limiter.reset()


def test_a_flood_of_wrong_keys_does_not_use_up_the_right_callers_allowance(monkeypatch):
    api.limiter.reset()
    monkeypatch.setattr(security, "API_KEY", "right-key")
    monkeypatch.setattr(security, "ALL_POSTS", parse_limit("3/minute"))
    client = TestClient(api.app)
    for _ in range(10):
        client.post("/generate", json={}, headers={"X-API-Key": "no"})
    assert client.post("/generate", json={}, headers={"X-API-Key": "right-key"}).status_code == 422
    api.limiter.reset()


def test_a_caller_within_each_addresss_own_limit_is_not_stopped(monkeypatch):
    api.limiter.reset()
    monkeypatch.setattr(security, "API_KEY", None)
    client = TestClient(api.app)
    others = [client.post("/machines/regex/to-nfa", json={"regex": "a"}).status_code for _ in range(100)]
    marks = [client.post("/teaching/mark", json={}).status_code for _ in range(600)]
    assert 429 not in others + marks
    api.limiter.reset()


def test_every_address_that_takes_a_body_asks_for_the_key():
    """The check before the body relies on this: no POST address is meant to be open."""
    paths = api.app.openapi()["paths"]
    posts = {path: methods["post"] for path, methods in paths.items() if "post" in methods}
    assert len(posts) > 10
    assert [path for path, post in posts.items() if {"APIKeyHeader": []} not in post.get("security", [])] == []

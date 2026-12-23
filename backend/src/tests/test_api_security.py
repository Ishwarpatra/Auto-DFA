"""
API security tests: authentication, request limits, rate limiting and time limits.
"""

import importlib.util
import os
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

import api
from api import app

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
        with patch("api.API_KEY", KEY):
            response = client.post("/oracle/verify", json=_oracle(), headers=headers)
        assert response.status_code == 401

    def test_accepted_with_the_key(self, client):
        with patch("api.API_KEY", KEY):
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

    def test_many_bad_items_give_a_short_error_list(self, client):
        response = client.post("/oracle/verify", json=_oracle(test_strings=[1] * 400))
        assert response.status_code == 422
        assert len(response.json()["detail"]) <= 5


# ---------------------------------------------------------------------------
# Request body size
# ---------------------------------------------------------------------------

class TestBodySizeLimit:
    @pytest.mark.parametrize("path", [
        "/generate", "/export/json", "/export/dot", "/oracle/verify",
    ])
    def test_oversized_json_body_refused(self, client, system, path):
        response = client.post(path, json={"prompt": "a" * 70_000})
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
        too_big = b"x" * (api.MAX_IMAGE_SIZE_BYTES + 200_000)
        with patch("api.API_KEY", KEY):
            response = client.post(
                "/reverse-engineer", files={"file": ("d.png", too_big, "image/png")}
            )
        assert response.status_code == 413

    def test_upload_over_the_json_limit_is_still_allowed(self, client):
        with patch("api.VisionAgent") as vision:
            vision.return_value.process_image.side_effect = ValueError("unreadable")
            response = client.post(
                "/reverse-engineer",
                files={"file": ("d.png", b"x" * 500_000, "image/png")},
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
        with patch("api.API_KEY", KEY), \
                patch("hmac.compare_digest", return_value=False) as compare:
            response = client.post("/generate", json={"prompt": "ends with 1"}, headers=AUTH)
        compare.assert_called_once_with(KEY.encode(), KEY.encode())
        assert response.status_code == 401

    def test_non_ascii_header_is_refused_not_crashed(self, client):
        with patch("api.API_KEY", KEY):
            response = client.post(
                "/generate",
                json={"prompt": "ends with 1"},
                headers={"X-API-Key": "cl\u00e9".encode("latin-1")},
            )
        assert response.status_code == 401


# ---------------------------------------------------------------------------
# B04: the server says clearly whether authentication is on
# ---------------------------------------------------------------------------

def _import_api_with(env):
    """Run api.py again under a different environment, without touching `api`."""
    spec = importlib.util.spec_from_file_location("api_env_copy", api.__file__)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(os.environ, env):
        spec.loader.exec_module(module)
    return module


class TestAuthConfiguration:
    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_api_key_means_unset(self, blank):
        # docker-compose's `API_KEY=${API_KEY:-}` yields an empty string, which
        # used to refuse every client except one sending an empty header.
        assert _import_api_with({"API_KEY": blank}).API_KEY is None

    def test_api_key_is_stripped(self):
        assert _import_api_with({"API_KEY": "abc\n"}).API_KEY == "abc"

    def test_startup_warns_when_authentication_is_off(self, system, caplog):
        with patch("api.API_KEY", None), patch("api.DFAGeneratorSystem", return_value=system):
            with TestClient(app):
                pass
        assert any(
            r.levelname == "WARNING" and "authentication is OFF" in r.getMessage()
            for r in caplog.records
        )

    def test_no_warning_when_a_key_is_set(self, system, caplog):
        with patch("api.API_KEY", KEY), patch("api.DFAGeneratorSystem", return_value=system):
            with TestClient(app):
                pass
        assert "authentication is OFF" not in caplog.text

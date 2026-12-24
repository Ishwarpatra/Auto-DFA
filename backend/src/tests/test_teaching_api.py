"""The /teaching endpoints."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import api
from api import app
from core.teaching import explain as explain_module
from web import security, work

SOLVED = {"states": ["q0", "q1", "q2"], "start_state": "q0", "accept_states": ["q2"],
          "transitions": {"q0": {"0": "q1", "1": "q0"}, "q1": {"0": "q1", "1": "q2"},
                          "q2": {"0": "q2", "1": "q2"}}}
WRONG = {**SOLVED, "transitions": {**SOLVED["transitions"], "q1": {"0": "q0", "1": "q2"}}}
MACHINE = {"states": ["a", "b", "c"], "alphabet": ["0", "1"], "start_state": "a", "accept_states": ["b", "c"],
           "transitions": {"a": {"0": "a", "1": "b"}, "b": {"0": "a", "1": "c"}, "c": {"0": "a", "1": "b"}}}


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    api.limiter.reset()
    yield
    api.limiter.reset()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_syllabi_topics_lessons_and_exercises_can_be_read(client):
    assert {s["id"] for s in client.get("/teaching/syllabi").json()} >= {"kiit", "vtu"}
    kiit = client.get("/teaching/syllabi/kiit").json()
    assert kiit["order_confirmed"] is False and kiit["topics"][0]["id"] == "dfa"
    assert client.get("/teaching/topics").json()[0]["id"] == "dfa"
    assert [lesson["id"] for lesson in client.get("/teaching/lessons").json()] == ["dfa-basics", "nfa-basics", "minimisation-basics"]
    assert client.get("/teaching/lessons/dfa-basics?level=exam").json()["blocks"]
    exercises = client.get("/teaching/exercises?topic=dfa").json()
    assert exercises and all("answer" not in e for e in exercises)
    assert len(client.get("/teaching/exercises").json()) > len(exercises)


@pytest.mark.parametrize("url", ["/teaching/syllabi/nowhere", "/teaching/lessons/nothing"])
def test_unknown_ids_give_404(client, url):
    response = client.get(url)
    assert response.status_code == 404 and response.json()["detail"]["error"]


def test_an_unknown_level_is_refused(client):
    assert client.get("/teaching/lessons/dfa-basics?level=expert").status_code == 422


def test_marking(client):
    right = client.post("/teaching/mark", json={"exercise_id": "dfa-01", "machine": SOLVED}).json()
    assert right["status"] == "correct" and right["counterexample"] is None
    wrong = client.post("/teaching/mark", json={"exercise_id": "dfa-01", "machine": WRONG}).json()
    assert wrong["status"] == "wrong" and wrong["counterexample"] == "001" and wrong["should_accept"] is True
    assert wrong["your_path"] == ["q0", "q1", "q0", "q0"]
    assert client.post("/teaching/mark", json={"exercise_id": "nope", "machine": SOLVED}).status_code == 404


@pytest.mark.parametrize("machine", [
    {**SOLVED, "states": ["q"] * 200},
    {**SOLVED, "states": ["q" * 100]},
    {**SOLVED, "transitions": {f"q{i}": {} for i in range(200)}},
    {**SOLVED, "transitions": {"q0": {str(i): "q0" for i in range(100)}}},
    {"states": ["q0"]},
])
def test_oversized_or_malformed_answers_are_refused(client, machine):
    response = client.post("/teaching/mark", json={"exercise_id": "dfa-01", "machine": machine})
    assert response.status_code == 422


def test_explain_a_request(client):
    response = client.post("/teaching/explain", json={"prompt": "contains 01", "level": "exam"})
    body = response.json()
    assert response.status_code == 200
    assert body["language"] == 'Strings of 0s and 1s that contain "01".'
    assert body["dfa"]["start_state"] == "q0" and body["explanation"]["argument"]


def test_explain_refuses_what_generate_refuses(client):
    response = client.post("/teaching/explain", json={"prompt": "equal number of 0s and 1s"})
    assert response.status_code == 400 and response.json()["detail"]["error"]


def test_explain_says_why_nothing_is_explained(client):
    response = client.post("/teaching/explain", json={"prompt": "length at least 60"})
    assert response.status_code == 422
    assert "too large" in response.json()["detail"]["error"]


def test_explain_gives_nothing_when_the_check_fails(client):
    with patch.object(explain_module.DeterministicValidator, "validate", return_value=(False, "Not checked.")):
        response = client.post("/teaching/explain", json={"prompt": "contains 01"})
    assert response.status_code == 422 and "explanation" not in response.json()


def test_minimise(client):
    body = client.post("/teaching/minimise", json={"machine": MACHINE}).json()
    assert body["groups"] == [["a"], ["b", "c"]]
    assert body["minimal"]["states"] == ["a", "{b,c}"]


@pytest.mark.parametrize("change", [
    {"start_state": "zz"},
    {"transitions": {"a": {"0": "zz"}}},
    {"alphabet": ["ab"]},
    {"alphabet": []},
    {"states": ["a", "a", "b", "c"]},
])
def test_minimise_refuses_a_broken_machine(client, change):
    response = client.post("/teaching/minimise", json={"machine": {**MACHINE, **change}})
    assert response.status_code in (400, 422), response.json()


def test_marking_and_reading_do_not_depend_on_the_compute_pool(client, monkeypatch):
    async def busy(*args):
        raise AssertionError("the pool refuses a request when a class fills it")

    monkeypatch.setattr(work.compute_pool, "run", busy)
    assert client.post("/teaching/mark", json={"exercise_id": "dfa-01", "machine": SOLVED}).status_code == 200
    assert client.get("/teaching/lessons/dfa-basics").status_code == 200


def test_a_class_of_80_can_mark_from_one_address(client):
    for _ in range(80):
        assert client.post("/teaching/mark", json={"exercise_id": "dfa-01", "machine": SOLVED}).status_code == 200


def test_explaining_is_limited(client):
    for _ in range(120):
        client.post("/teaching/explain", json={"prompt": "nonsense words"})
    assert client.post("/teaching/explain", json={"prompt": "contains 01"}).status_code == 429


@pytest.mark.parametrize("path,body", [
    ("/teaching/mark", {"exercise_id": "dfa-01", "machine": SOLVED}),
    ("/teaching/explain", {"prompt": "contains 01"}),
    ("/teaching/minimise", {"machine": MACHINE}),
])
def test_the_api_key_protects_the_post_endpoints(client, monkeypatch, path, body):
    monkeypatch.setattr(security, "API_KEY", "test-key")
    assert client.post(path, json=body).status_code == 401
    assert client.post(path, json=body, headers={"X-API-Key": "test-key"}).status_code == 200


def test_the_root_lists_the_teaching_addresses(client):
    listed = client.get("/").json()["endpoints"]
    for path in ("/teaching/syllabi", "/teaching/lessons", "/teaching/exercises", "/teaching/mark",
                 "/teaching/explain", "/teaching/minimise"):
        assert path in listed

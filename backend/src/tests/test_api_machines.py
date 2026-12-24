"""The /machines endpoints: what they answer, what they refuse, and who may call them."""
import pytest
from fastapi.testclient import TestClient

import api
from core.machines import ConversionError
from tests.test_cfg_pda import AN_BN, HAND_AN_BN
from tests.test_nfa import ENDS_01
from tests.test_turing import PLUS_ONE
from web import security
from web.routers import machines


@pytest.fixture(autouse=True)
def fresh_rate_limits():
    api.limiter.reset()
    yield
    api.limiter.reset()


@pytest.fixture
def client():
    return TestClient(api.app)


def post(client, path, body, **kwargs):
    return client.post(f"/machines/{path}", json=body, **kwargs)


def test_running_an_nfa(client):
    reply = post(client, "nfa/run", {"nfa": ENDS_01, "word": "01"})
    assert reply.status_code == 200
    body = reply.json()
    assert body["machine"] == "nfa" and body["outcome"] == "accepted"
    assert body["path"] == [{"state": "q0", "position": 0}, {"state": "q1", "position": 1},
                            {"state": "q2", "position": 2}]
    assert "valid" not in body  # nothing here compares a machine with an English sentence


def test_converting_an_nfa_to_a_dfa(client):
    body = post(client, "nfa/to-dfa", {"nfa": ENDS_01}).json()
    assert set(body) == {"dfa", "subsets", "steps", "checked"}
    assert set(body["dfa"]) == {"states", "alphabet", "transitions", "start_state", "accept_states", "reasoning"}
    assert body["checked"] == {"max_length": 6, "words": 127}


@pytest.mark.parametrize("body", [
    {"nfa": {**ENDS_01, "start_state": "nowhere"}, "word": ""},
    {"nfa": {**ENDS_01, "machine": "pda"}, "word": ""},
    {"nfa": ENDS_01},
    {"nfa": ENDS_01, "word": "0" * 201},
])
def test_a_bad_request_is_refused(client, body):
    assert post(client, "nfa/run", body).status_code == 422


def test_a_name_that_is_not_text_is_refused_without_a_crash(client):
    raw = ('{"nfa":{"states":["\\ud800"],"alphabet":[],"start_state":"\\ud800",'
           '"accept_states":[],"transitions":{}},"word":"\\ud800"}')
    reply = client.post("/machines/nfa/run", content=raw, headers={"Content-Type": "application/json"})
    assert reply.status_code == 422


def test_a_word_outside_the_alphabet_is_a_400_with_the_reason(client):
    reply = post(client, "nfa/run", {"nfa": ENDS_01, "word": "2"})
    assert reply.status_code == 400
    assert "not in the alphabet" in reply.json()["detail"]["error"]


def test_a_failed_self_check_returns_an_error_and_no_result(client, monkeypatch):
    def fail(nfa):
        raise ConversionError("differs")

    monkeypatch.setattr(machines, "subset_construction", fail)
    reply = post(client, "nfa/to-dfa", {"nfa": ENDS_01})
    assert reply.status_code == 500
    assert set(reply.json()) == {"detail"}


def test_the_api_key_is_required_when_set(client, monkeypatch):
    monkeypatch.setattr(security, "API_KEY", "test-secret-key")
    assert post(client, "nfa/to-dfa", {"nfa": ENDS_01}).status_code == 401
    assert post(client, "nfa/to-dfa", {"nfa": ENDS_01}, headers={"X-API-Key": "test-secret-key"}).status_code == 200


def test_120_requests_a_minute_are_shared_by_all_machine_endpoints(client):
    for _ in range(120):
        assert post(client, "nfa/run", {"nfa": ENDS_01, "word": ""}).status_code == 200
    assert post(client, "nfa/to-dfa", {"nfa": ENDS_01}).status_code == 429


def test_the_root_lists_the_addresses(client):
    listed = client.get("/").json()["endpoints"]
    for route in machines.router.routes:
        assert route.path in listed


def test_converting_a_regular_expression(client):
    body = post(client, "regex/to-nfa", {"regex": "(a+b)*a"}).json()
    assert set(body) == {"read_as", "nfa", "steps", "checked"}
    assert body["read_as"] == "(a|b)*a" and body["nfa"]["machine"] == "nfa"
    # What comes out can be sent straight back in.
    run = post(client, "nfa/run", {"nfa": body["nfa"], "word": "ba"})
    assert run.json()["outcome"] == "accepted"


def test_an_unreadable_expression_is_a_400(client):
    reply = post(client, "regex/to-nfa", {"regex": "a+"})
    assert reply.status_code == 400
    assert "ends where" in reply.json()["detail"]["error"]
    assert post(client, "regex/to-nfa", {"regex": "a" * 101}).status_code == 422


def test_running_a_grammar_and_its_pda(client):
    run = post(client, "cfg/run", {"cfg": AN_BN, "word": "ab"}).json()
    assert run["machine"] == "cfg" and run["outcome"] == "accepted"
    assert run["tree"][0] == {"symbol": "S", "children": [1, 2, 3]}

    converted = post(client, "cfg/to-pda", {"cfg": AN_BN}).json()
    assert set(converted) == {"pda", "checked"}
    assert converted["pda"]["accept_by"] == "final_state"
    again = post(client, "pda/run", {"pda": converted["pda"], "word": "ab"}).json()
    assert again["machine"] == "pda" and again["outcome"] == "accepted"
    assert again["path"][0] == {"state": "q0", "position": 0, "stack": ["Z"]}

    by_stack = post(client, "cfg/to-pda", {"cfg": AN_BN, "accept_by": "empty_stack"}).json()
    assert by_stack["pda"]["accept_by"] == "empty_stack"


def test_a_grammar_too_large_to_decide_is_a_400(client):
    heavy = {"variables": ["S"], "terminals": ["a"], "start_variable": "S",
             "rules": {"S": [["S"] * 10] * 99 + [["a"]]}}
    reply = post(client, "cfg/run", {"cfg": heavy, "word": "a" * 200})
    assert reply.status_code == 400 and "too large" in reply.json()["detail"]["error"]


def test_running_a_turing_machine(client):
    body = post(client, "tm/run", {"tm": PLUS_ONE, "word": "1"}).json()
    assert body["machine"] == "tm" and body["outcome"] == "accepted" and body["limit"] == 10_000
    assert body["final_tape"] == {"first": -1, "cells": ["1", "0"]}
    assert "valid" not in body


def test_an_endless_turing_machine_is_reported_as_undecided(client):
    endless = {**PLUS_ONE, "transitions": {"right": {"_": ["right", "_", "R"]}}}
    body = post(client, "tm/run", {"tm": endless, "word": ""}).json()
    assert body["outcome"] == "undecided" and len(body["path"]) == 10_000


@pytest.mark.parametrize("path, body", [
    ("nfa/run", {"nfa": ENDS_01, "word": ""}),
    ("nfa/to-dfa", {"nfa": ENDS_01}),
    ("regex/to-nfa", {"regex": "a"}),
    ("cfg/run", {"cfg": AN_BN, "word": ""}),
    ("cfg/to-pda", {"cfg": AN_BN}),
    ("pda/run", {"pda": HAND_AN_BN, "word": ""}),
    ("tm/run", {"tm": PLUS_ONE, "word": ""}),
])
def test_a_misspelt_field_is_refused_not_ignored(client, path, body):
    assert post(client, path, body).status_code == 200
    assert post(client, path, {**body, "acceptby": "empty_stack"}).status_code == 422

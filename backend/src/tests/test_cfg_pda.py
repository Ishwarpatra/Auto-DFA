"""Context-free grammars and pushdown automata."""
import pytest

from core.machines import CFG, PDA, ConversionError, MachineError, cfg_to_pda
from tests.reference import words
from tests.reference_machines import grammar_words, random_grammar

AN_BN = {"variables": ["S"], "terminals": ["a", "b"], "start_variable": "S",
         "rules": {"S": [["a", "S", "b"], []]}}
PALINDROMES = {"variables": ["S"], "terminals": ["a", "b"], "start_variable": "S",
               "rules": {"S": [["a", "S", "a"], ["b", "S", "b"], ["a"], ["b"], []]}}
BRACKETS = {"variables": ["S"], "terminals": ["(", ")"], "start_variable": "S",
            "rules": {"S": [["S", "S"], ["(", "S", ")"], []]}}


def is_an_bn(word):
    return len(word) % 2 == 0 and word == "a" * (len(word) // 2) + "b" * (len(word) // 2)


def is_palindrome(word):
    return word == word[::-1]


def is_balanced(word):
    depth = 0
    for symbol in word:
        depth += 1 if symbol == "(" else -1
        if depth < 0:
            return False
    return depth == 0


KNOWN = [(AN_BN, is_an_bn), (PALINDROMES, is_palindrome), (BRACKETS, is_balanced)]


def check_tree(grammar, tree, word):
    """Every node follows a rule, and the leaves, left to right, spell the word."""
    def spell(index):
        node = tree[index]
        if "children" not in node:
            assert node["symbol"] in grammar["terminals"]
            return node["symbol"]
        body = [tree[child]["symbol"] for child in node["children"]]
        assert body in grammar["rules"][node["symbol"]]
        return "".join(spell(child) for child in node["children"])

    assert tree[0]["symbol"] == grammar["start_variable"]
    assert spell(0) == word


@pytest.mark.parametrize("grammar, belongs", KNOWN)
def test_known_grammars(grammar, belongs):
    cfg = CFG(**grammar)
    for word in words(grammar["terminals"], 8):
        result = cfg.run(word)
        assert result["outcome"] == ("accepted" if belongs(word) else "rejected"), word
        if belongs(word):
            check_tree(grammar, result["tree"], word)
        else:
            assert result["tree"] is None


@pytest.mark.parametrize("first", range(0, 2000, 500))
def test_random_grammars_agree_with_a_brute_force_list(first):
    for seed in range(first, first + 500):
        grammar = random_grammar(seed)
        cfg = CFG(**grammar)
        language = grammar_words(grammar, 6)["S"]
        for word in words("ab", 6):
            result = cfg.run(word)
            assert (result["outcome"] == "accepted") == (word in language), f"seed {seed}, word {word!r}"
            if word in language:
                check_tree(grammar, result["tree"], word)


def test_a_variable_in_the_word_is_not_mistaken_for_a_terminal():
    cfg = CFG(**AN_BN)
    assert cfg.accepts("S") is False and cfg.accepts("aSb") is False and cfg.accepts("x") is False


def test_long_words_are_decided():
    assert CFG(**AN_BN).run("a" * 100 + "b" * 100)["outcome"] == "accepted"
    assert CFG(**AN_BN).run("a" * 101 + "b" * 99)["outcome"] == "rejected"
    ambiguous = {"variables": ["S"], "terminals": ["a"], "start_variable": "S", "rules": {"S": [["S", "S"], ["a"]]}}
    check_tree(ambiguous, CFG(**ambiguous).run("a" * 200)["tree"], "a" * 200)


def test_a_grammar_too_large_for_the_word_is_refused_not_guessed():
    heavy = {"variables": ["S"], "terminals": ["a"], "start_variable": "S",
             "rules": {"S": [["S"] * 10] * 99 + [["a"]]}}
    with pytest.raises(MachineError, match="too large"):
        CFG(**heavy).run("a" * 200)


def test_a_tree_too_large_to_draw_is_left_out_but_the_answer_is_not():
    names = ["S", "A", "B", "C", "D"]
    rules = {name: [[following] * 10] for name, following in zip(names, names[1:])}
    rules["D"] = [[]]
    result = CFG(variables=names, terminals=[], start_variable="S", rules=rules).run("")
    assert result["outcome"] == "accepted" and result["tree"] is None
    assert "too large" in result["tree_note"]


@pytest.mark.parametrize("change", [
    {"start_variable": "T"},
    {"rules": {"T": [[]]}},
    {"rules": {"S": [["T"]]}},
    {"rules": {"S": [["\u03b5"]]}},
    {"variables": ["S", "a"]},
    {"variables": [f"V{i}" for i in range(30)] + ["S"]},
    {"rules": {"S": [["a"] * 11]}},
    {"rules": {"S": [["a"]] * 101}},
    {"terminals": ["a", "b", "ab"]},
])
def test_a_grammar_that_does_not_hold_together_is_refused(change):
    with pytest.raises(ValueError):
        CFG(**{**AN_BN, **change})


# --- pushdown automata ---

# a^n b^n by hand, with n >= 0.
HAND_AN_BN = {
    "states": ["p", "q", "f"], "alphabet": ["a", "b"], "stack_alphabet": ["Z", "A"],
    "start_state": "p", "start_symbol": "Z", "accept_states": ["f"],
    "transitions": {
        "p": {"a": {"Z": [["p", ["A", "Z"]]], "A": [["p", ["A", "A"]]]},
              "": {"Z": [["q", ["Z"]]], "A": [["q", ["A"]]]}},
        "q": {"b": {"A": [["q", []]]}, "": {"Z": [["f", ["Z"]]]}},
    },
}


def test_a_hand_written_pda():
    pda = PDA(**HAND_AN_BN)
    for word in words("ab", 8):
        assert pda.run(word)["outcome"] == ("accepted" if is_an_bn(word) else "rejected"), word
    assert pda.run("ab")["path"] == [
        {"state": "p", "position": 0, "stack": ["Z"]},
        {"state": "p", "position": 1, "stack": ["A", "Z"]},
        {"state": "q", "position": 1, "stack": ["A", "Z"]},
        {"state": "q", "position": 2, "stack": ["Z"]},
        {"state": "f", "position": 2, "stack": ["Z"]},
    ]


def test_accepting_by_empty_stack_is_a_different_question():
    by_stack = {**HAND_AN_BN, "accept_states": [], "accept_by": "empty_stack"}
    assert PDA(**by_stack).run("ab")["outcome"] == "rejected"   # Z is never popped
    by_stack["transitions"] = {**HAND_AN_BN["transitions"],
                               "q": {"b": {"A": [["q", []]]}, "": {"Z": [["f", []]]}}}
    pda = PDA(**by_stack)
    for word in words("ab", 6):
        assert pda.run(word)["outcome"] == ("accepted" if is_an_bn(word) else "rejected"), word


def loop(push):
    return PDA(states=["p"], alphabet=["a"], stack_alphabet=["Z"], start_state="p", start_symbol="Z",
               accept_states=[], transitions={"p": {"": {"Z": [["p", push]]}}})


def test_a_pda_that_never_stops_is_undecided_not_rejected():
    result = loop(["Z", "Z"]).run("a")       # the stack grows for ever
    assert result["outcome"] == "undecided" and result["path"] is None
    assert result["limit"] == 10_000 and result["stack_limit"] == 250
    assert loop(["Z"]).run("a")["outcome"] == "rejected"   # only one configuration: every run was followed


@pytest.mark.parametrize("change", [
    {"start_symbol": "B"},
    {"accept_by": "either"},
    {"transitions": {"p": {"a": {"B": [["p", []]]}}}},
    {"transitions": {"p": {"a": {"Z": [["nowhere", []]]}}}},
    {"transitions": {"p": {"a": {"Z": [["p", ["B"]]]}}}},
    {"transitions": {"p": {"x": {"Z": [["p", []]]}}}},
    {"transitions": {"p": {"a": {"Z": [["p", ["A"] * 11]]}}}},
    {"transitions": {"p": {"a": {"Z": [["p", []]] * 201}}}},
])
def test_a_pda_that_does_not_hold_together_is_refused(change):
    with pytest.raises(ValueError):
        PDA(**{**HAND_AN_BN, **change})


# --- grammar to PDA ---

def follows_the_arrows(pda, word, path):
    assert path[0] == {"state": pda.start_state, "position": 0, "stack": [pda.start_symbol]}
    for before, after in zip(path, path[1:]):
        read = word[before["position"]:after["position"]]
        top, rest = before["stack"][0], before["stack"][1:]
        pushed = after["stack"][:len(after["stack"]) - len(rest)]
        assert after["stack"] == pushed + rest
        assert (after["state"], pushed) in [(t, list(p)) for t, p in pda.transitions[before["state"]][read][top]]
    assert path[-1]["position"] == len(word)


@pytest.mark.parametrize("accept_by", ["final_state", "empty_stack"])
@pytest.mark.parametrize("grammar, belongs", KNOWN)
def test_the_pda_of_a_known_grammar_accepts_its_words_only(grammar, belongs, accept_by):
    result = cfg_to_pda(CFG(**grammar), accept_by)
    pda = result["pda"]
    assert pda.accept_by == accept_by
    for word in words(grammar["terminals"], 6):
        run = pda.run(word)
        if belongs(word):
            assert run["outcome"] == "accepted", word
            follows_the_arrows(pda, word, run["path"])
        else:
            assert run["outcome"] != "accepted", word


def test_the_pda_never_contradicts_its_random_grammar():
    for seed in range(150):
        grammar = random_grammar(seed)
        language = grammar_words(grammar, 4)["S"]
        pda = cfg_to_pda(CFG(**grammar))["pda"]
        for word in words("ab", 4):
            outcome = pda.run(word)["outcome"]
            if outcome != "undecided":
                assert (outcome == "accepted") == (word in language), f"seed {seed}, word {word!r}"


def test_the_conversion_reports_what_it_could_not_compare():
    assert cfg_to_pda(CFG(**AN_BN))["checked"] == {"max_length": 6, "words": 127}
    # S is nullable, so the stack of S -> S S can grow for ever without reading anything.
    nullable = {"variables": ["S"], "terminals": ["a", "b"], "start_variable": "S",
                "rules": {"S": [["S", "S"], ["a"], []]}}
    checked = cfg_to_pda(CFG(**nullable))["checked"]
    assert checked["words"] == 127 and checked["undecided"] == 120     # all but a, aa, ... aaaaaa and ""


@pytest.mark.parametrize("accept_by", ["final_state", "empty_stack"])
def test_every_word_is_compared_for_a_left_recursive_expression_grammar(accept_by):
    expressions = {
        "variables": ["E", "T", "F"], "terminals": ["+", "*", "(", ")", "x"], "start_variable": "E",
        "rules": {"E": [["E", "+", "T"], ["T"]], "T": [["T", "*", "F"], ["F"]], "F": [["(", "E", ")"], ["x"]]},
    }
    assert cfg_to_pda(CFG(**expressions), accept_by)["checked"] == {"max_length": 3, "words": 156}


def test_the_check_still_catches_a_wrong_pda(monkeypatch):
    real = PDA.search

    def drops_a_rule(pda, word, *args, **kwargs):
        return (False, None) if word == "ab" else real(pda, word, *args, **kwargs)

    monkeypatch.setattr(PDA, "search", drops_a_rule)
    with pytest.raises(ConversionError):
        cfg_to_pda(CFG(**AN_BN))


def test_the_bottom_symbol_does_not_clash_with_a_variable():
    grammar = {"variables": ["S", "Z"], "terminals": ["a"], "start_variable": "S",
               "rules": {"S": [["Z"]], "Z": [["a"]]}}
    pda = cfg_to_pda(CFG(**grammar))["pda"]
    assert pda.start_symbol == "Z0" and pda.run("a")["outcome"] == "accepted"

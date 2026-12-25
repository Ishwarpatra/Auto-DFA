"""
Two refusals found by the past paper test.

"Palindromes of length 3" was answered with "no DFA exists", which is false: a length
limit leaves finitely many strings. And "over a,b" was not read as an alphabet.

Expected languages are plain Python predicates that share nothing with the app.
"""
import pytest

from core.architect import ArchitectAgent
from core.limits import PromptError
from core.models import LogicSpec
from core.prompt_parser import parse_prompt
from core.teaching.meanings import describe
from core.validator import DeterministicValidator
from tests.test_prompt_correctness import words


def build(prompt):
    spec = parse_prompt(prompt)
    dfa = ArchitectAgent(model_name="test").design(spec)
    ok, message = DeterministicValidator().validate(dfa, spec)
    assert ok, message
    return dfa


def palindrome(word):
    return word == word[::-1]


PALINDROMES = [
    ("palindromes of length 3 over {m,n}", "mn", lambda w: len(w) == 3 and palindrome(w)),
    ("palindromes over {a,b} of length 3", "ab", lambda w: len(w) == 3 and palindrome(w)),
    ("strings of length 3 that are palindromes", "01", lambda w: len(w) == 3 and palindrome(w)),
    ("strings over {a,b} that are palindromes of length 4", "ab", lambda w: len(w) == 4 and palindrome(w)),
    ("design a DFA that accepts palindromes of length at most 4 over {a,b}", "ab",
     lambda w: len(w) <= 4 and palindrome(w)),
    ("all binary palindromes with length less than 6", "01", lambda w: len(w) < 6 and palindrome(w)),
    ("strings over {a,b,c} of length 5 that are palindromes", "abc", lambda w: len(w) == 5 and palindrome(w)),
    ("strings over {a,b} of length 3 that are not palindromes", "ab", lambda w: len(w) == 3 and not palindrome(w)),
    ("palindromes of length 4 over {a,b} and start with a", "ab",
     lambda w: len(w) == 4 and palindrome(w) and w[:1] == "a"),
    # every string over one symbol reads the same both ways
    ("strings over {a} that are palindromes", "a", lambda w: True),
]


@pytest.mark.parametrize("prompt,alphabet,predicate", PALINDROMES, ids=[p[0] for p in PALINDROMES])
def test_palindromes_of_limited_length(prompt, alphabet, predicate):
    dfa = build(prompt)
    assert sorted(dfa.alphabet) == sorted(alphabet)
    for word in words(sorted(alphabet), 8):
        assert dfa.accepts(word) == predicate(word), f"wrong answer on {word!r}"


@pytest.mark.parametrize("prompt", [
    "palindromes",
    "strings that are palindromes",
    "strings that are not palindromes",
    "palindromes of length at least 3",
    "palindromes of even length",
    "strings that are palindromes or have length 2",
    "palindromes and contains aa",
])
def test_palindromes_without_a_limit_are_refused_truthfully(prompt):
    with pytest.raises(PromptError) as refused:
        parse_prompt(prompt)
    message = str(refused.value)
    assert "no DFA exists" not in message or "of any length" in message, message


def test_the_refusal_says_how_to_ask():
    with pytest.raises(PromptError, match='of any length.*"palindromes of length 3"'):
        parse_prompt("palindromes")


def test_too_many_palindromes_are_refused():
    with pytest.raises(PromptError, match="too long"):
        parse_prompt("palindromes of length 40 over {a,b}")


def test_a_spec_sent_directly_is_limited_too():
    spec = LogicSpec(logic_type="SHORT_PALINDROME", target="40", alphabet=["a", "b"])
    with pytest.raises(PromptError, match="too long"):
        ArchitectAgent(model_name="test").design(spec)


SAME_AS_BRACES = [
    ("strings over a,b that do not contain ab", "strings over {a,b} that do not contain ab"),
    ("strings over a, b that do not contain ab", "strings over {a,b} that do not contain ab"),
    ("strings over a and b that do not contain ab", "strings over {a,b} that do not contain ab"),
    ("strings over a, b and c containing abc", "strings over {a,b,c} containing abc"),
    ("strings over a, b, and c containing abc", "strings over {a,b,c} containing abc"),
    ("strings over 0,1 ending with 01", "strings over {0,1} ending with 01"),
    ("strings over 0 and 1 with an even number of 1s", "strings over {0,1} with an even number of 1s"),
    ("strings over the alphabet a,b that end with b", "strings over {a,b} that end with b"),
    ("strings with an even number of a over a,b", "strings with an even number of a over {a,b}"),
    ("over a,b, strings that start with a", "over {a,b}, strings that start with a"),
    ("strings over m,n of length 3", "strings over {m,n} of length 3"),
]


@pytest.mark.parametrize("plain,braced", SAME_AS_BRACES, ids=[p[0] for p in SAME_AS_BRACES])
def test_an_alphabet_without_braces(plain, braced):
    assert parse_prompt(plain) == parse_prompt(braced)


@pytest.mark.parametrize("prompt", [
    "strings over 0,1 and a length of 3",
    "strings over a,b and a run of 3",
])
def test_an_article_is_never_read_as_a_symbol(prompt):
    try:
        spec = parse_prompt(prompt)
    except PromptError:
        return
    assert sorted(spec.alphabet) in (["0", "1"], ["a", "b"])


def test_the_explanation_reads_as_a_sentence():
    text = describe(parse_prompt("strings over {a,b} of length 3 that are not palindromes"))
    assert text == "Strings over {a, b} that have length exactly 3 and (are not palindromes of at most 3 symbols)."

"""The shared simulator, with a DFA and with a machine that has several runs."""
from core.machines import DFA, simulate


class EndsWithAB:
    """A small NFA: accepts strings over {a, b} that end with 'ab'."""

    def start(self, word):
        return 0, 0

    def moves(self, config, word):
        state, position = config
        if position == len(word):
            return
        symbol = word[position]
        if state == 0:
            yield 0, position + 1
            if symbol == "a":
                yield 1, position + 1
        elif state == 1 and symbol == "b":
            yield 2, position + 1

    def is_accepting(self, config, word):
        return config == (2, len(word))


class Forever:
    """A machine that never halts and never accepts."""

    def start(self, word):
        return 0

    def moves(self, config, word):
        yield config + 1

    def is_accepting(self, config, word):
        return False


def test_every_run_is_followed():
    assert simulate(EndsWithAB(), "aaab", 100) is True
    assert simulate(EndsWithAB(), "aba", 100) is False


def test_a_machine_that_reaches_the_limit_is_undecided_not_rejecting():
    assert simulate(Forever(), "", 50) is None


def test_a_dfa_reads_one_symbol_per_move():
    ends_with_1 = DFA(states=["q0", "q1"], alphabet=["0", "1"], start_state="q0", accept_states=["q1"],
                      transitions={"q0": {"0": "q0", "1": "q1"}, "q1": {"0": "q0", "1": "q1"}})
    assert simulate(ends_with_1, "01", 3) is True
    assert simulate(ends_with_1, "10", 3) is False
    assert simulate(ends_with_1, "01", 2) is None
    assert ends_with_1.accepts("01") and not ends_with_1.accepts("0x1")

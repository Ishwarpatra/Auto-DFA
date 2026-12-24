"""
Reference implementations for the machine types (NFA, regex, grammar, PDA, TM).

Nothing here imports the code under test. A machine is read only as the JSON
object docs/machine_formats.md describes, and every algorithm is written to be
easy to check by eye rather than fast.
"""
import random


def _closure(nfa, states):
    """Add epsilon targets until nothing changes."""
    found = set(states)
    while True:
        more = {target for state in found for target in nfa["transitions"].get(state, {}).get("", [])}
        if more <= found:
            return frozenset(found)
        found |= more


def _step(nfa, states, symbol):
    return _closure(nfa, {t for s in states for t in nfa["transitions"].get(s, {}).get(symbol, [])})


def nfa_accepts(nfa, word):
    states = _closure(nfa, {nfa["start_state"]})
    for symbol in word:
        states = _step(nfa, states, symbol)
    return bool(states & set(nfa["accept_states"]))


def same_language(nfa, dfa):
    """
    Walk the NFA and a total DFA together over every reachable pair. True means
    they agree on strings of every length, not only on the ones tried.
    """
    start = (_closure(nfa, {nfa["start_state"]}), dfa.start_state)
    seen = {start}
    waiting = [start]
    while waiting:
        states, state = waiting.pop()
        if bool(states & set(nfa["accept_states"])) != (state in dfa.accept_states):
            return False
        for symbol in nfa["alphabet"]:
            pair = (_step(nfa, states, symbol), dfa.transitions[state][symbol])
            if pair not in seen:
                seen.add(pair)
                waiting.append(pair)
    return True


def random_nfa(seed):
    rng = random.Random(seed)
    states = [f"q{i}" for i in range(rng.randint(1, 5))]
    alphabet = ["a", "b"][: rng.randint(1, 2)]
    transitions = {}
    for state in states:
        for symbol in alphabet + [""]:
            chance = 0.12 if symbol == "" else 0.3
            targets = [t for t in states if rng.random() < chance]
            if targets:
                transitions.setdefault(state, {})[symbol] = targets
    return {
        "states": states,
        "alphabet": alphabet,
        "start_state": rng.choice(states),
        "accept_states": [s for s in states if rng.random() < 0.3],
        "transitions": transitions,
    }


def grammar_words(grammar, max_length):
    """Every word up to max_length that each variable derives, by repeating the rules until nothing is new."""
    found = {variable: set() for variable in grammar["variables"]}
    changed = True
    while changed:
        changed = False
        for variable, alternatives in grammar["rules"].items():
            for body in alternatives:
                built = {""}
                for symbol in body:
                    choices = found.get(symbol, {symbol})
                    built = {left + right for left in built for right in choices
                             if len(left + right) <= max_length}
                if not built <= found[variable]:
                    found[variable] |= built
                    changed = True
    return found


def random_grammar(seed):
    """A small grammar; empty, unit and left-recursive rules all occur."""
    rng = random.Random(seed)
    variables = ["S", "A", "B"][: rng.randint(1, 3)]
    symbols = variables + ["a", "b", "a", "b"]
    rules = {v: [[rng.choice(symbols) for _ in range(rng.randint(0, 3))] for _ in range(rng.randint(1, 3))]
             for v in variables}
    return {"variables": variables, "terminals": ["a", "b"], "start_variable": "S", "rules": rules}


def tm_run(tm, word, limit):
    """(outcome, steps taken, non-blank cells by position). Every whole configuration is remembered."""
    blank = tm["blank"]
    tape = [blank] * (limit + 1) + list(word) + [blank] * (limit + 1)
    origin = head = limit + 1
    state, steps, seen = tm["start_state"], 0, set()
    while True:
        if state in tm["accept_states"]:
            outcome = "accepted"
            break
        here = (state, head, "".join(tape))
        if here in seen:
            outcome = "loops"
            break
        seen.add(here)
        move = tm["transitions"].get(state, {}).get(tape[head])
        if move is None:
            outcome = "rejected"
            break
        if steps == limit:
            outcome = "undecided"
            break
        state, tape[head], direction = move
        head += 1 if direction == "R" else -1
        steps += 1
    return outcome, steps, {i - origin: symbol for i, symbol in enumerate(tape) if symbol != blank}


def random_tm(seed):
    rng = random.Random(seed)
    states = ["p", "q", "r"][: rng.randint(1, 3)]
    transitions = {}
    for state in states:
        for symbol in "ab_":
            if rng.random() < 0.7:
                move = [rng.choice(states + ["f"]), rng.choice("ab_"), rng.choice("LR")]
                transitions.setdefault(state, {})[symbol] = move
    return {"states": states + ["f"], "alphabet": ["a", "b"], "tape_alphabet": ["a", "b", "_"], "blank": "_",
            "start_state": "p", "accept_states": ["f"], "transitions": transitions}


def pda_accepts(pda, word, limit, max_stack):
    """True, False or None (a limit was hit), trying every move with no shortcuts."""
    start = (pda["start_state"], 0, (pda["start_symbol"],))
    seen, waiting, cut = {start}, [start], False
    for state, position, stack in waiting:  # grows while it is walked
        if position == len(word):
            if (not stack) if pda["accept_by"] == "empty_stack" else state in pda["accept_states"]:
                return True
        if not stack:
            continue
        for read in [""] + ([word[position]] if position < len(word) else []):
            for target, push in pda["transitions"].get(state, {}).get(read, {}).get(stack[0], []):
                following = (target, position + len(read), tuple(push) + stack[1:])
                if following in seen:
                    continue
                if len(following[2]) > max_stack or len(seen) >= limit:
                    cut = True
                    continue
                seen.add(following)
                waiting.append(following)
    return None if cut else False


def random_pda(seed):
    """Both acceptance modes; some have the grammar converter's shape, some do not."""
    rng = random.Random(seed)
    accept_by = rng.choice(["empty_stack", "final_state"])
    shaped = rng.random() < 0.5
    states = ["p", "f"]
    transitions = {}
    for state in states:
        for read in ["", "a", "b"]:
            for top in "ZXY":
                for _ in range(2):
                    if rng.random() > 0.25:
                        continue
                    target = rng.choice(states)
                    if shaped and top == "Z":
                        push = [rng.choice("XY") for _ in range(rng.randint(0, 2))] + ["Z"]
                        target, push = (target, push) if target == "p" else ("f", ["Z"])
                    elif shaped:
                        push = [rng.choice("XY") for _ in range(rng.randint(0, 2))]
                        target = "p"
                    else:
                        push = [rng.choice("ZXY") for _ in range(rng.randint(0, 2))]
                    transitions.setdefault(state, {}).setdefault(read, {}).setdefault(top, []).append([target, push])
    return {"states": states, "alphabet": ["a", "b"], "stack_alphabet": ["Z", "X", "Y"], "start_state": "p",
            "start_symbol": "Z", "accept_states": ["f"], "accept_by": accept_by, "transitions": transitions}

"""
DFA builders, one for each kind of atomic condition.

Each returns a plain dict with the fields of the DFA model.
"""
from typing import Any, Dict, List, Sequence

from . import counts


def build_starts_with_dfa(alphabet: List[str], pattern: str) -> Dict[str, Any]:
    """
    Build a DFA that accepts strings starting with the given pattern.
    
    States: q0, q1, ..., q{len(pattern)} (accept), and q_dead (reject sink)
    - On matching the prefix, we reach the accept state and stay there.
    - On mismatch before reaching accept, we go to dead state.
    """
    n = len(pattern)
    
    # States: q0 to q{n} for matching progress, plus q_dead for rejection
    states = [f"q{i}" for i in range(n + 1)] + ["q_dead"]
    start = "q0"
    accept_state = f"q{n}"
    accept = [accept_state]
    
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    
    # Transitions for matching states (q0 to q{n-1})
    for i in range(n):
        current = f"q{i}"
        for sym in alphabet:
            if sym == pattern[i]:
                # Match: advance to next state
                transitions[current][sym] = f"q{i+1}"
            else:
                # Mismatch: go to dead state permanently
                transitions[current][sym] = "q_dead"
    
    # Accept state: once we've matched the prefix, any symbol keeps us accepting
    for sym in alphabet:
        transitions[accept_state][sym] = accept_state
    
    # Dead state: sink - all transitions loop back
    for sym in alphabet:
        transitions["q_dead"][sym] = "q_dead"
    
    return {
        "states": states, 
        "alphabet": alphabet, 
        "start_state": start, 
        "accept_states": accept, 
        "transitions": transitions
    }


def build_substring_dfa(alphabet: List[str], pattern: str, match_at_end_only: bool = False) -> Dict[str, Any]:
    """
    Build a DFA that matches strings containing the given pattern.
    
    - match_at_end_only=True: for ENDS_WITH (only accept if pattern is at end)
    - Default: for CONTAINS (accept and stay accepted once pattern found)
    """
    m = len(pattern)
    
    # Build KMP failure function for efficient transitions
    pi: List[int] = [0] * m
    k: int = 0
    for i in range(1, m):
        while k > 0 and pattern[k] != pattern[i]:
            k = pi[k - 1]
        if pattern[k] == pattern[i]:
            k += 1
        pi[i] = k

    def next_len(j: int, c: str) -> int:
        """Compute next state given current prefix length j and input symbol c."""
        while j > 0 and (j >= m or pattern[j] != c):
            j = pi[j - 1]
        if j < m and pattern[j] == c:
            return j + 1
        return j

    # q0..q{m}: how much of the pattern has been matched
    states = [f"q{i}" for i in range(m + 1)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    accept_state = f"q{m}"
    
    # Build transitions
    for j in range(m + 1):
        name = f"q{j}"
        for sym in alphabet:
            if j == m:
                # We're at the "pattern matched" state
                if match_at_end_only:
                    # For ENDS_WITH: after matching, if more input comes,
                    # we need KMP-like fallback to handle overlapping matches
                    ns = next_len(j, sym)
                    transitions[name][sym] = f"q{ns}"
                else:
                    # For CONTAINS:
                    # Once matched, stay in this state (trap)
                    transitions[name][sym] = name
            else:
                ns = next_len(j, sym)
                transitions[name][sym] = f"q{ns}"
    
    # Determine accept states
    return {
        "states": states,
        "alphabet": alphabet,
        "start_state": "q0",
        "accept_states": [accept_state],
        "transitions": transitions
    }


def build_no_consecutive_dfa(alphabet: List[str], target: str) -> Dict[str, Any]:
    """Accept strings in which `target` never occurs twice in a row."""
    d = build_substring_dfa(alphabet, target * 2)
    full = d["accept_states"][0]  # reached once target + target has been read
    name = lambda state: "sink" if state == full else state
    return {
        "states": [name(s) for s in d["states"]],
        "alphabet": alphabet,
        "start_state": d["start_state"],
        "accept_states": [s for s in d["states"] if s != full],
        "transitions": {name(s): {c: name(n) for c, n in row.items()} for s, row in d["transitions"].items()},
    }


def build_exact_length_dfa(alphabet: List[str], n: int) -> Dict[str, Any]:
    states = [f"q{i}" for i in range(n + 2)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for i in range(n + 1):
        for sym in alphabet:
            if i < n:
                transitions[f"q{i}"][sym] = f"q{i+1}"
            else:
                transitions[f"q{n}"][sym] = f"q{n+1}"
    for sym in alphabet:
        transitions[f"q{n+1}"][sym] = f"q{n+1}"
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": [f"q{n}"], "transitions": transitions}


def build_min_length_dfa(alphabet: List[str], n: int) -> Dict[str, Any]:
    states = [f"q{i}" for i in range(n + 1)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for i in range(n):
        for sym in alphabet:
            transitions[f"q{i}"][sym] = f"q{i+1}"
    for sym in alphabet:
        transitions[f"q{n}"][sym] = f"q{n}"
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": [f"q{n}"], "transitions": transitions}


def build_max_length_dfa(alphabet: List[str], n: int) -> Dict[str, Any]:
    states = [f"q{i}" for i in range(n + 2)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for i in range(n):
        for sym in alphabet:
            transitions[f"q{i}"][sym] = f"q{i+1}"
    for sym in alphabet:
        transitions[f"q{n}"][sym] = f"q{n+1}"
        transitions[f"q{n+1}"][sym] = f"q{n+1}"
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": [f"q{i}" for i in range(n + 1)], "transitions": transitions}


def build_length_mod_k_dfa(alphabet: List[str], k: int, r: int = 0) -> Dict[str, Any]:
    states = [f"q{i}" for i in range(k)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for i in range(k):
        for sym in alphabet:
            transitions[f"q{i}"][sym] = f"q{(i + 1) % k}"
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": [f"q{r % k}"], "transitions": transitions}


def build_count_mod_k_dfa(alphabet: List[str], target_symbol: str, k: int, r: int = 0) -> Dict[str, Any]:
    states = [f"q{i}" for i in range(k)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for i in range(k):
        for sym in alphabet:
            transitions[f"q{i}"][sym] = f"q{(i + (1 if sym == target_symbol else 0)) % k}"
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": [f"q{r % k}"], "transitions": transitions}


def build_min_count_dfa(alphabet: List[str], target_symbol: str, min_count: int) -> Dict[str, Any]:
    """
    Build a DFA that accepts strings with at least min_count occurrences of target_symbol.
    Uses states to track the count up to min_count, then stays in accepting state.
    """
    if min_count <= 0:
        # If min count is 0 or less, accept all strings
        states = ["q_accept"]
        transitions = {"q_accept": {sym: "q_accept" for sym in alphabet}}
        return {
            "states": states,
            "alphabet": alphabet,
            "start_state": "q_accept",
            "accept_states": ["q_accept"],
            "transitions": transitions
        }

    # States: q0 (0 matches), q1 (1 match), ..., qN (N matches and beyond)
    states = [f"q{i}" for i in range(min_count + 1)]
    transitions = {s: {} for s in states}

    # For each state, define transitions
    for i in range(min_count + 1):
        for sym in alphabet:
            if sym == target_symbol:
                # If we match the target symbol
                if i < min_count:
                    # Move to next count state
                    transitions[f"q{i}"][sym] = f"q{i+1}"
                else:
                    # Stay in the final state (have enough matches)
                    transitions[f"q{i}"][sym] = f"q{min_count}"
            else:
                # If we don't match the target symbol
                if i < min_count:
                    # Stay in current state
                    transitions[f"q{i}"][sym] = f"q{i}"
                else:
                    # Stay in final state
                    transitions[f"q{i}"][sym] = f"q{min_count}"

    # Accept states: all states from min_count onwards
    accept_states = [f"q{i}" for i in range(min_count, min_count + 1)]

    return {
        "states": states,
        "alphabet": alphabet,
        "start_state": "q0",
        "accept_states": accept_states,
        "transitions": transitions
    }


def build_max_count_dfa(alphabet: List[str], target_symbol: str, max_count: int) -> Dict[str, Any]:
    """
    Build a DFA that accepts strings with at most max_count occurrences of target_symbol.
    Uses states to track the count up to max_count, then goes to rejecting sink.
    """
    # States: q0 (0 matches), q1 (1 match), ..., qN (N matches), q_over (too many)
    states = [f"q{i}" for i in range(max_count + 1)] + ["q_over"]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}

    # For each counting state, define transitions
    for i in range(max_count + 1):
        for sym in alphabet:
            if sym == target_symbol:
                # If we match the target symbol
                if i < max_count:
                    # Move to next count state
                    transitions[f"q{i}"][sym] = f"q{i+1}"
                else:
                    # Too many matches, go to rejecting state
                    transitions[f"q{i}"][sym] = "q_over"
            else:
                # If we don't match the target symbol
                if i <= max_count:
                    # Stay in current state
                    transitions[f"q{i}"][sym] = f"q{i}"

    # Transition from overflow state
    for sym in alphabet:
        transitions["q_over"][sym] = "q_over"

    # Accept states: all states up to max_count
    accept_states = [f"q{i}" for i in range(max_count + 1)]

    return {
        "states": states,
        "alphabet": alphabet,
        "start_state": "q0",
        "accept_states": accept_states,
        "transitions": transitions
    }


def build_divisible_by_dfa(alphabet: List[str], k: int) -> Dict[str, Any]:
    """
    Build a DFA that accepts strings representing numbers divisible by k.
    This function is now base-agnostic and works with any ordered alphabet.
    """
    # Determine base and mapping based on the alphabet
    base = len(alphabet)
    mapping = {sym: idx for idx, sym in enumerate(alphabet)}

    # Validate that all symbols in alphabet are single characters for numeric interpretation
    if not all(len(sym) == 1 for sym in alphabet):
        raise ValueError("DIVISIBLE_BY: all alphabet symbols must be single characters for numeric interpretation")

    states = [f"r{r}" for r in range(k)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for r in range(k):
        for sym in alphabet:
            d = mapping.get(sym, 0)
            new_r = (r * base + d) % k
            transitions[f"r{r}"][sym] = f"r{new_r}"
    return {"states": states, "alphabet": alphabet, "start_state": "r0", "accept_states": ["r0"], "transitions": transitions}


def build_product_even_dfa(alphabet: List[str]) -> Dict[str, Any]:
    """
    Build a DFA that accepts strings where the product of all symbols is even.
    In numeric contexts, this means at least one even digit is present.
    """
    if not all(s.isdigit() and len(s) == 1 for s in alphabet):
        raise ValueError("The product of the symbols is only defined for digit alphabets.")
    even_symbols = {s for s in alphabet if int(s) % 2 == 0}

    states = ['q0', 'q1']
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    for sym in alphabet:
        transitions['q0'][sym] = 'q1' if sym in even_symbols else 'q0'
        transitions['q1'][sym] = 'q1'
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": ['q1'], "transitions": transitions}


def build_same_ends_dfa(alphabet: List[str]) -> Dict[str, Any]:
    """Non-empty strings whose first and last symbol are the same."""
    states, transitions = ["q0"], {"q0": {c: f"y{i}" for i, c in enumerate(alphabet)}}
    for i, first in enumerate(alphabet):
        states += [f"y{i}", f"n{i}"]
        row = {c: f"y{i}" if c == first else f"n{i}" for c in alphabet}
        transitions[f"y{i}"], transitions[f"n{i}"] = dict(row), dict(row)
    return {"states": states, "alphabet": alphabet, "start_state": "q0",
            "accept_states": [f"y{i}" for i in range(len(alphabet))], "transitions": transitions}


def build_short_palindrome_dfa(alphabet: List[str], n: int) -> Dict[str, Any]:
    """Palindromes of at most n symbols: a tree of every word, with equal branches shared."""
    levels = [[""]]
    for _ in range(n):
        levels.append([word + c for word in levels[-1] for c in alphabet])
    # state 0 is the trap; two words share a state when they behave alike from then on
    rows: List[tuple] = [(False, (0,) * len(alphabet))]
    known = {rows[0]: 0}
    state_of: Dict[str, int] = {}
    for level in reversed(levels):
        for word in level:
            row = (word == word[::-1], tuple(state_of.get(word + c, 0) for c in alphabet))
            if row not in known:
                known[row] = len(rows)
                rows.append(row)
            state_of[word] = known[row]
    # start first, so that it is q0; the trap comes last
    order = list(range(len(rows) - 1, -1, -1))
    name = {state: f"q{i}" for i, state in enumerate(order)}
    return {"states": [name[s] for s in order], "alphabet": alphabet, "start_state": name[state_of[""]],
            "accept_states": [name[s] for s in order if rows[s][0]],
            "transitions": {name[s]: {c: name[rows[s][1][i]] for i, c in enumerate(alphabet)} for s in order}}


def build_blocks_dfa(alphabet: List[str], blocks: Sequence[tuple]) -> Dict[str, Any]:
    """
    Words repeated in turn, each block (word, low, high or None, step).

    One node for every symbol written out, then the subset construction. The answer
    has a trap state and is not minimized.
    """
    arrows: List[Dict[str, int]] = [{}]
    skips: List[List[int]] = [[]]

    def node() -> int:
        arrows.append({})
        skips.append([])
        return len(arrows) - 1

    def spell(at: int, word: str, copies: int) -> int:
        for symbol in word * copies:
            arrows[at][symbol] = node()
            at = arrows[at][symbol]
        return at

    at = 0
    for word, low, high, step in blocks:
        end = node()
        if high is None:
            hub = spell(at, word, low)
            skips[hub].append(end)
            skips[spell(hub, word, step)].append(hub)
        else:
            for copies in range(high + 1):
                if copies >= low and (copies - low) % step == 0:
                    skips[at].append(end)
                if copies < high:
                    at = spell(at, word, 1)
        at = end

    def closed(nodes) -> frozenset:
        found, waiting = set(nodes), list(nodes)
        while waiting:
            for following in skips[waiting.pop()]:
                if following not in found:
                    found.add(following)
                    waiting.append(following)
        return frozenset(found)

    sets = [closed([0])]
    index = {sets[0]: 0}
    transitions: Dict[str, Dict[str, str]] = {}
    for i, current in enumerate(sets):  # grows while it is walked
        row = {}
        for symbol in alphabet:
            following = closed([arrows[n][symbol] for n in current if symbol in arrows[n]])
            if following not in index:
                index[following] = len(sets)
                sets.append(following)
            row[symbol] = f"q{index[following]}"
        transitions[f"q{i}"] = row
    return {"states": list(transitions), "alphabet": alphabet, "start_state": "q0",
            "accept_states": [f"q{i}" for i, nodes in enumerate(sets) if at in nodes],
            "transitions": transitions}


def build_value_mod_dfa(alphabet: List[str], k: int, r: int) -> Dict[str, Any]:
    """Strings whose value as a number leaves remainder r when divided by k."""
    return {**build_divisible_by_dfa(alphabet, k), "accept_states": [f"r{r}"]}


def build_symbol_at_dfa(alphabet: List[str], n: int, symbol: str) -> Dict[str, Any]:
    """Strings whose n-th symbol (counting from 1) is the given one."""
    states = [f"q{i}" for i in range(n)] + ["yes", "no"]
    transitions = {f"q{i}": {c: f"q{i + 1}" for c in alphabet} for i in range(n - 1)}
    transitions[f"q{n - 1}"] = {c: "yes" if c == symbol else "no" for c in alphabet}
    for end in ("yes", "no"):
        transitions[end] = {c: end for c in alphabet}
    return {"states": states, "alphabet": alphabet, "start_state": "q0", "accept_states": ["yes"],
            "transitions": transitions}


def build_symbol_at_end_dfa(alphabet: List[str], n: int, symbol: str) -> Dict[str, Any]:
    """
    Strings whose n-th symbol from the end is the given one. A state records which
    of the last n symbols were that symbol, one bit each, the newest lowest.
    """
    size = 1 << n
    states = [f"m{mask}" for mask in range(size)]
    transitions = {f"m{mask}": {c: f"m{((mask << 1) | (c == symbol)) & (size - 1)}" for c in alphabet}
                   for mask in range(size)}
    return {"states": states, "alphabet": alphabet, "start_state": "m0",
            "accept_states": [f"m{mask}" for mask in range(size) if mask >> (n - 1)], "transitions": transitions}


def build_occurrences_dfa(alphabet: List[str], pattern: str, n: int, at_least: bool) -> Dict[str, Any]:
    """
    Strings with at least (or at most) n occurrences of the pattern, overlapping
    ones counted. A state is (occurrences so far, how much of the pattern the
    string now ends with).
    """
    def ending(text: str) -> int:
        return next((size for size in range(min(len(text), len(pattern) - 1), 0, -1)
                     if text.endswith(pattern[:size])), 0)

    decided = n if at_least else n + 1      # from this count on the answer is settled

    def step(state, symbol):
        count, matched = state
        if count == decided:
            return state
        text = pattern[:matched] + symbol
        count += text.endswith(pattern)
        return (count, 0) if count == decided else (count, ending(text))

    start = (0, 0)
    names, queue, transitions = {start: "s0"}, [start], {}
    for state in queue:
        row = {}
        for symbol in alphabet:
            following = step(state, symbol)
            if following not in names:
                names[following] = f"s{len(names)}"
                queue.append(following)
            row[symbol] = names[following]
        transitions[names[state]] = row
    accepts = [name for (count, _), name in names.items() if (count >= n if at_least else count <= n)]
    return {"states": list(names.values()), "alphabet": alphabet, "start_state": "s0",
            "accept_states": accepts, "transitions": transitions}


def _explore(alphabet: List[str], start, step, accepting) -> Dict[str, Any]:
    """The DFA of the states reachable from start under step."""
    names, queue, transitions = {start: "s0"}, [start], {}
    for state in queue:
        row = {}
        for symbol in alphabet:
            following = step(state, symbol)
            if following not in names:
                names[following] = f"s{len(names)}"
                queue.append(following)
            row[symbol] = names[following]
        transitions[names[state]] = row
    return {"states": list(names.values()), "alphabet": alphabet, "start_state": "s0",
            "accept_states": [name for state, name in names.items() if accepting(state)], "transitions": transitions}


def build_followed_by_dfa(alphabet: List[str], first: str, then: str) -> Dict[str, Any]:
    """
    Every occurrence of first is immediately followed by then. A state is the longest
    ending of the string that may still grow into first + then, or None once one failed.
    """
    whole = first + then

    def step(state, symbol):
        if state is None:
            return None
        text = state + symbol
        for i in range(len(text)):
            if text.startswith(first, i) and not then.startswith(text[i + len(first):][:len(then)]):
                return None
        return next((text[-size:] for size in range(min(len(text), len(whole) - 1), 0, -1)
                     if text.endswith(whole[:size])), "")

    def accepting(state):
        # an occurrence still waiting for its followers is an ending that starts with first
        return state is not None and not any(state.startswith(first, i) for i in range(len(state)))

    return _explore(alphabet, "", step, accepting)


def build_not_before_dfa(alphabet: List[str], first: str, second: str) -> Dict[str, Any]:
    """No first symbol anywhere before a second symbol."""
    def step(state, symbol):
        if state == "broken" or (state == "seen" and symbol == second):
            return "broken"
        return "seen" if symbol == first else state

    return _explore(alphabet, "clean", step, lambda state: state != "broken")


def build_value_bound_dfa(alphabet: List[str], bound: int, at_least: bool) -> Dict[str, Any]:
    """The string read as a number is at least (or at most) bound."""
    base = len(alphabet)

    def step(value, symbol):
        return min(value * base + alphabet.index(symbol), bound + 1)

    return _explore(alphabet, 0, step, lambda value: value >= bound if at_least else value <= bound)


def build_count_difference_dfa(alphabet: List[str], first: str, second: str, k: int) -> Dict[str, Any]:
    """The count of first minus the count of second is a multiple of k."""
    return _explore(alphabet, 0, lambda d, c: (d + (c == first) - (c == second)) % k, lambda d: d == 0)


def build_digit_sum_dfa(alphabet: List[str], k: int, r: int) -> Dict[str, Any]:
    """The sum of the digits leaves remainder r when divided by k."""
    return _explore(alphabet, 0, lambda total, c: (total + int(c, 16)) % k, lambda total: total == r)


def build_count_compare_dfa(alphabet: List[str], comparison: counts.Comparison) -> Dict[str, Any]:
    """The remainders of two weighted counts, or of one and a number. State: (left, right) so far."""
    left, right = comparison.left, comparison.right
    add_left = dict(left.weights)
    add_right = dict(right.weights) if right else {}

    def step(state, c):
        grown = (state[0] + add_left.get(c, 0)) % left.modulus
        return grown, (state[1] + add_right.get(c, 0)) % right.modulus if right else state[1]

    return _explore(alphabet, (0, 0 if right else comparison.number), step,
                    lambda state: counts.holds(comparison, state[0], state[1]))


def build_same_affixes_dfa(alphabet: List[str], k: int, least: int) -> Dict[str, Any]:
    """
    The first k symbols are the last k, in a string of at least `least` symbols (never less than k).
    State: (the first k so far, the latest k, the length as far as it matters).
    """
    def step(state, c):
        head, tail, length = state
        return head if len(head) == k else head + c, (tail + c)[-k:], min(least, length + 1)

    return _explore(alphabet, ("", "", 0), step, lambda state: state[2] == least and state[0] == state[1])


def build_occurs_within_dfa(alphabet: List[str], pattern: str, before: int, after: int) -> Dict[str, Any]:
    """
    Some occurrence of the pattern has at least `before` symbols in front of it and at most `after`
    behind it. State: (symbols read, as far as it matters; the ending that may grow into the
    pattern; symbols since the last occurrence far enough in, or -1 if it is too far back).
    """
    size = len(pattern)

    def step(state, c):
        read, ending, since = state
        read = min(before + size, read + 1)
        text = ending + c
        if text.endswith(pattern) and read == before + size:
            since = 0
        elif since >= 0:
            since = since + 1 if since < after else -1
        ending = next((text[-n:] for n in range(min(len(text), size - 1), 0, -1) if text.endswith(pattern[:n])), "")
        return read, ending, since

    return _explore(alphabet, (0, "", -1), step, lambda state: state[2] >= 0)

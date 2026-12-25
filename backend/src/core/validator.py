import logging
import re
from collections import deque
from typing import Tuple, List, Dict

from . import blocks, counts
from .models import DFA, LogicSpec

logger = logging.getLogger(__name__)

# Upper bound on (DFA state, reference state) pairs explored by validate().
MAX_CHECK_PAIRS = 200_000


class DeterministicValidator:
    def __init__(self):
        pass

    @staticmethod
    def validate_structure(dfa: DFA) -> Tuple[bool, str]:
        """
        Validate that the DFA satisfies structural mathematical integrity constraints:
        - start_state is in states
        - accept_states is a subset of states
        - all transition keys and target states belong to states
        - all transition symbols belong to alphabet
        """
        if not dfa.states:
            return False, "DFA states set cannot be empty."
        states, alphabet = set(dfa.states), set(dfa.alphabet)
        if dfa.start_state not in states:
            return False, f"Start state '{dfa.start_state}' is not in states set."
        for acc in dfa.accept_states:
            if acc not in states:
                return False, f"Accept state '{acc}' is not in states set."
        for state, transitions in dfa.transitions.items():
            if state not in states:
                return False, f"Transition source state '{state}' is not in states set."
            for sym, dest in transitions.items():
                if sym not in alphabet:
                    return False, f"Transition symbol '{sym}' is not in alphabet."
                if dest not in states:
                    return False, f"Transition target state '{dest}' is not in states set."
        return True, "Valid DFA structure"

    def validate(self, dfa: DFA, spec: LogicSpec) -> Tuple[bool, str]:
        """
        Check that the DFA accepts exactly the language of the spec, on every
        string of every length, and return (is_valid, message).

        The DFA is walked side by side with a reference machine built directly
        from the definition of each condition. A True result is a proof; anything
        that cannot be checked is reported as not valid.
        """
        structure_ok, structure_msg = self.validate_structure(dfa)
        if not structure_ok:
            return False, structure_msg
        if spec.unverified:
            return False, "Not checked: this reading of the request was proposed by a language model."
        if set(dfa.alphabet) != set(spec.alphabet):
            return False, f"Alphabet mismatch: the DFA uses {dfa.alphabet}, the request uses {spec.alphabet}."
        try:
            start, step, accepts = self._reference(spec, spec.alphabet)
        except (ValueError, TypeError, AttributeError, IndexError) as error:
            return False, f"Not checked: there is no reference for this condition ({error})."

        symbols = sorted(dfa.alphabet)
        accept_states = set(dfa.accept_states)
        # None stands for "no transition": the DFA rejects from then on.
        first = (dfa.start_state, start)
        seen = {first}
        queue = deque([(dfa.start_state, start, "")])
        while queue:
            state, ref, word = queue.popleft()
            actual = state in accept_states
            expected = accepts(ref)
            if actual != expected:
                return False, f"FAIL: '{word}' -> Got {actual}, Expected {expected}"
            for symbol in symbols:
                nxt = dfa.transitions.get(state, {}).get(symbol) if state is not None else None
                pair = (nxt, step(ref, symbol))
                if pair not in seen:
                    if len(seen) >= MAX_CHECK_PAIRS:
                        return False, "Not checked: this automaton is too large to verify."
                    seen.add(pair)
                    queue.append((pair[0], pair[1], word + symbol))
        return True, "Passed"

    @staticmethod
    def _radix(alphabet: List[str]) -> Tuple[int, Dict[str, int]]:
        """How symbols are read as digits when a string is treated as a number."""
        symbols = set(alphabet)
        if symbols == {"0", "1"}:
            return 2, {"0": 0, "1": 1}
        if symbols == {"0", "1", "2"}:
            return 3, {"0": 0, "1": 1, "2": 2}
        if symbols == set("01234567"):
            return 8, {c: int(c) for c in symbols}
        if symbols == set("0123456789abcdef"):
            return 16, {c: int(c, 16) for c in symbols}
        if len(alphabet) == 2 and all(len(sym) == 1 for sym in alphabet):
            low, high = sorted(alphabet)
            return 2, {low: 0, high: 1}
        if all(sym.isdigit() and len(sym) == 1 for sym in alphabet):
            return 10, {c: int(c) for c in alphabet}
        raise ValueError("unsupported alphabet for numeric interpretation")

    @staticmethod
    def _digits(alphabet: List[str]) -> Dict[str, int]:
        """What each symbol adds to a digit sum. Any digits will do: a sum needs no base."""
        if all(len(c) == 1 and c in "0123456789" for c in alphabet) or set(alphabet) == set("0123456789abcdef"):
            return {c: int(c, 16) for c in alphabet}
        raise ValueError("A sum of digits needs an alphabet of digits.")

    def _reference(self, spec: LogicSpec, alphabet: List[str]):
        """
        Return (start, step, accepts) for the spec's language.

        Deliberately written with plain string operations and counters, sharing
        nothing with the DFA builders it is used to check.
        """
        lt = spec.logic_type.strip().upper()
        t = spec.target

        if lt in ("AND", "OR", "NOT"):
            parts = [self._reference(child, alphabet) for child in spec.children]
            if not parts:
                raise ValueError(f"{lt} without conditions")
            combine = {"AND": all, "OR": any, "NOT": lambda values: not list(values)[0]}[lt]
            return (
                tuple(p[0] for p in parts),
                lambda state, c: tuple(p[1](s, c) for p, s in zip(parts, state)),
                lambda state: combine(p[2](s) for p, s in zip(parts, state)),
            )

        def overlap(seen: str, pattern: str) -> str:
            """Longest suffix of seen that is also a prefix of pattern."""
            for size in range(min(len(seen), len(pattern)), 0, -1):
                if seen.endswith(pattern[:size]):
                    return pattern[:size]
            return ""

        if lt in ("STARTS_WITH", "NOT_STARTS_WITH"):
            wanted = lt == "STARTS_WITH"
            # state: the input so far while it is still a prefix of t, then True/False
            def step(state, c):
                if isinstance(state, bool):
                    return state
                grown = state + c
                if grown.startswith(t):
                    return True
                return grown if t.startswith(grown) else False
            return (True if not t else ""), step, lambda s: (s is True) == wanted

        if lt in ("ENDS_WITH", "NOT_ENDS_WITH"):
            wanted = lt == "ENDS_WITH"
            return "", lambda s, c: overlap(s + c, t), lambda s: (s == t) == wanted

        if lt in ("CONTAINS", "NOT_CONTAINS", "NO_CONSECUTIVE"):
            pattern = t * 2 if lt == "NO_CONSECUTIVE" else t
            wanted = lt == "CONTAINS"

            def step(state, c):
                if state is True:
                    return True
                grown = overlap(state + c, pattern)
                return True if grown == pattern else grown
            return (True if not pattern else ""), step, lambda s: (s is True) == wanted

        if lt in ("EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH", "MIN_COUNT", "MAX_COUNT"):
            if lt.endswith("COUNT"):
                symbol, _, number = t.partition(":")
            else:
                symbol, number = None, t
            n = int(number)
            test = {"EXACT": lambda s: s == n, "MIN": lambda s: s >= n, "MAX": lambda s: s <= n}[lt.split("_")[0]]
            # counting stops at n + 1: every larger value behaves the same
            return 0, lambda s, c: min(n + 1, s + (symbol is None or c == symbol)), test

        if lt == "LENGTH_MOD":
            r, k = (int(x) for x in t.split(":"))
            if k <= 0:
                raise ValueError("modulus must be positive")
            return 0, lambda s, c: (s + 1) % k, lambda s: s == r % k

        if lt in ("COUNT_MOD", "EVEN_COUNT", "ODD_COUNT"):
            if lt == "COUNT_MOD":
                symbol, r_text, k_text = t.split(":")
                r, k = int(r_text), int(k_text)
            else:
                symbol, r, k = t, int(lt == "ODD_COUNT"), 2
            if k <= 0 or not symbol:
                raise ValueError("invalid count condition")
            return 0, lambda s, c: (s + (c == symbol)) % k, lambda s: s == r % k

        if lt in ("DIVISIBLE_BY", "NOT_DIVISIBLE_BY", "EVEN_NUMBER"):
            k = 2 if lt == "EVEN_NUMBER" else int(t)
            if k <= 0:
                raise ValueError("divisor must be positive")
            base, digit = self._radix(alphabet)
            wanted = lt != "NOT_DIVISIBLE_BY"
            return 0, lambda s, c: (s * base + digit[c]) % k, lambda s: (s == 0) == wanted

        if lt == "FOLLOWED_BY":
            first, then = t.split(":")
            if not first or not then:
                raise ValueError("invalid order condition")

            def step(state, c):
                seen, owed, failed = state
                failed = failed or any(then[j] != c for j in owed)
                owed = frozenset(j + 1 for j in owed if then[j] == c and j + 1 < len(then))
                grown = overlap(seen + c, first)
                if grown == first:
                    owed |= {0}
                    grown = overlap(first[1:], first)
                return grown, owed, failed
            return ("", frozenset(), False), step, lambda s: not s[1] and not s[2]

        if lt == "NOT_BEFORE":
            first, second = t.split(":")
            return ((False, False), lambda s, c: (s[0] or c == first, s[1] or (s[0] and c == second)),
                    lambda s: not s[1])

        if lt in ("VALUE_MIN", "VALUE_MAX"):
            n, at_least = int(t), lt == "VALUE_MIN"
            base, digit = self._radix(alphabet)
            return 0, lambda s, c: min(n + 1, s * base + digit[c]), lambda s: s >= n if at_least else s <= n

        if lt == "COUNT_DIFF_MOD":
            first, second, k_text = t.split(":")
            k = int(k_text)
            if k <= 0:
                raise ValueError("divisor must be positive")
            return ((0, 0), lambda s, c: ((s[0] + (c == first)) % k, (s[1] + (c == second)) % k),
                    lambda s: s[0] == s[1])

        if lt == "SAME_AFFIXES":
            k, least = (int(x) for x in t.split(":"))
            if not 1 <= k <= least:
                raise ValueError("invalid number of symbols")
            return (("", "", 0), lambda s, c: ((s[0] + c)[:k], (s[1] + c)[-k:], min(least, s[2] + 1)),
                    lambda s: s[2] >= least and s[0] == s[1])

        if lt == "OCCURS_WITHIN":
            pattern, low, high = t.split(":")
            size, before, after = len(pattern), int(low), int(high)

            def step(state, c):
                count, window, since = state
                count, window = min(before + size, count + 1), (window + c)[-size:]
                if window == pattern and count >= before + size:
                    return count, window, 0
                return count, window, None if since is None or since >= after else since + 1
            return (0, "", None), step, lambda s: s[2] is not None

        if lt == "COUNT_COMPARE":
            comparison = counts.decode(t)
            right = comparison.right
            compare = counts.OPERATORS[comparison.op]
            weights = [dict(comparison.left.weights), dict(right.weights) if right else {}]
            moduli = [comparison.left.modulus, right.modulus if right else 1]

            def step(state, c):
                return tuple((state[i] + weights[i].get(c, 0)) % moduli[i] for i in (0, 1))
            return (0, 0), step, lambda s: compare(s[0], s[1] if right else comparison.number)

        if lt == "SUM_MOD":
            r, k = (int(x) for x in t.split(":"))
            if not 0 <= r < k:
                raise ValueError("invalid remainder condition")
            digit = self._digits(alphabet)
            # a digit that is a multiple of k adds nothing, so it need not be counted
            symbols = sorted(d for d in digit if digit[d] % k)
            # state: how often each digit was read, modulo k. With more than two digits that
            # is too many states to check, so the running sum is kept instead.
            few = len(symbols) <= 2
            return ((0,) * len(symbols) if few else 0,
                    (lambda s, c: tuple((n + (c == d)) % k for n, d in zip(s, symbols))) if few
                    else (lambda s, c: (s + digit[c]) % k),
                    (lambda s: sum(n * digit[d] for n, d in zip(s, symbols)) % k == r) if few
                    else (lambda s: s == r))

        if lt == "BLOCKS":
            parts = blocks.decode(t)
            return (blocks.start(parts), lambda s, c: blocks.step(parts, s, c),
                    lambda s: blocks.accepts(parts, s))

        if lt == "SHORT_PALINDROME":
            n = int(t)
            # state: the word so far, or None once it is over the limit
            return ("", lambda s, c: None if s is None or len(s) == n else s + c,
                    lambda s: s is not None and s == s[::-1])

        if lt == "SAME_ENDS":
            # state: the first symbol, and whether the last one read matches it
            return (None, False), lambda s, c: (c, True) if s[0] is None else (s[0], c == s[0]), lambda s: s[1]

        if lt == "VALUE_MOD":
            r, k = (int(x) for x in t.split(":"))
            if not 0 <= r < k:
                raise ValueError("invalid remainder condition")
            base, digit = self._radix(alphabet)
            return 0, lambda s, c: (s * base + digit[c]) % k, lambda s: s == r

        if lt == "SYMBOL_AT":
            place, symbol = t.split(":")
            n = int(place)
            # state: symbols read while fewer than n, then whether the n-th matched
            return (0, False), lambda s, c: (s[0] + 1, c == symbol) if s[0] < n else s, lambda s: s[0] == n and s[1]

        if lt == "SYMBOL_AT_END":
            place, symbol = t.split(":")
            n = int(place)
            # state: for each of the last n symbols, whether it was the one asked about
            return (), lambda s, c: (s + (c == symbol,))[-n:], lambda s: len(s) == n and s[0]

        if lt in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):
            pattern, number = t.split(":")
            n, at_least = int(number), lt == "MIN_OCCURRENCES"
            if not pattern:
                raise ValueError("invalid occurrence condition")

            def step(state, c):
                seen, count = state
                grown = overlap(seen + c, pattern)
                if grown == pattern:
                    # the next occurrence may begin inside this one
                    return overlap(pattern[1:], pattern), min(n + 1, count + 1)
                return grown, count
            return ("", 0), step, lambda s: s[1] >= n if at_least else s[1] <= n

        if lt in ("PRODUCT_EVEN", "PRODUCT_ODD"):
            even = self._even_symbols(alphabet)
            wanted = lt == "PRODUCT_EVEN"
            return False, lambda s, c: s or c in even, lambda s: s == wanted

        raise ValueError(f"unknown condition '{lt}'")

    @staticmethod
    def _even_symbols(alphabet: List[str]) -> set:
        """Symbols that make a product even."""
        if set(alphabet) == {"0", "1"}:
            return {"0"}
        if len(alphabet) == 2 and all(len(sym) == 1 and not sym.isdigit() for sym in alphabet):
            return {alphabet[0]}
        return {sym for sym in alphabet if sym.isdigit() and int(sym) % 2 == 0}

    def get_truth(self, s: str, spec: LogicSpec, debug: bool = False) -> bool:
        lt = spec.logic_type.strip().upper()
        t = spec.target
        result = False

        # Recursive
        if lt == "AND":
            return all(self.get_truth(s, child, debug) for child in spec.children)
        if lt == "OR":
            return any(self.get_truth(s, child, debug) for child in spec.children)
        if lt == "NOT":
            return not self.get_truth(s, spec.children[0], debug)

        # Atomic
        if lt == "STARTS_WITH":
            result = s.startswith(t)
        elif lt == "NOT_STARTS_WITH":
            result = not s.startswith(t)
        elif lt == "ENDS_WITH":
            result = s.endswith(t)
        elif lt == "NOT_ENDS_WITH":
            result = not s.endswith(t)
        elif lt == "CONTAINS":
            result = t in s
        elif lt == "NOT_CONTAINS":
            result = t not in s
        elif lt == "NO_CONSECUTIVE":
            result = (t * 2) not in s
        elif lt == "DIVISIBLE_BY":
            try:
                k = int(t)
                base, digit = self._radix(spec.alphabet)
                num = 0
                for ch in s:
                    num = num * base + digit[ch]
                result = (num % k == 0)
            except (ValueError, TypeError, KeyError, ZeroDivisionError) as error:
                if debug:
                    logger.debug(f"DIVISIBLE_BY cannot be evaluated: {error}")
                result = False
        elif lt == "NOT_DIVISIBLE_BY":
            try:
                result = not self.get_truth(s, LogicSpec(logic_type="DIVISIBLE_BY", target=t, alphabet=spec.alphabet))
            except Exception:
                result = False
        elif lt == "EVEN_NUMBER":
            try:
                result = self.get_truth(s, LogicSpec(logic_type="DIVISIBLE_BY", target="2", alphabet=spec.alphabet))
            except Exception:
                result = False
        elif lt == "EXACT_LENGTH":
            try:
                n = int(t)
                result = len(s) == n
            except (ValueError, TypeError):
                result = False
        elif lt == "MIN_LENGTH":
            try:
                n = int(t)
                result = len(s) >= n
            except (ValueError, TypeError):
                result = False
        elif lt == "MAX_LENGTH":
            try:
                n = int(t)
                result = len(s) <= n
            except (ValueError, TypeError):
                result = False
        elif lt == "LENGTH_MOD":
            try:
                r_str, k_str = t.split(":")
                r, k = int(r_str), int(k_str)
                result = (len(s) % k == r % k)
            except (ValueError, TypeError, AttributeError):
                result = False
        elif lt == "COUNT_MOD":
            # target is "symbol:remainder:divisor"
            try:
                sym, r_str, k_str = t.split(":")
                r, k = int(r_str), int(k_str)
                result = (s.count(sym) % k) == (r % k)
            except (ValueError, ZeroDivisionError, AttributeError):
                result = False
        elif lt in ("MIN_COUNT", "MAX_COUNT"):
            try:
                sym, count = t.split(":")
                result = s.count(sym) >= int(count) if lt == "MIN_COUNT" else s.count(sym) <= int(count)
            except (ValueError, TypeError, AttributeError):
                result = False
        elif lt == "FOLLOWED_BY":
            first, then = t.split(":")
            result = all(s.startswith(then, i + len(first)) for i in range(len(s)) if s.startswith(first, i))
        elif lt == "NOT_BEFORE":
            first, second = t.split(":")
            result = first not in s or second not in s[s.index(first) + 1:]
        elif lt in ("VALUE_MIN", "VALUE_MAX"):
            base, digit = self._radix(spec.alphabet)
            num = 0
            for ch in s:
                num = num * base + digit[ch]
            result = num >= int(t) if lt == "VALUE_MIN" else num <= int(t)
        elif lt == "COUNT_DIFF_MOD":
            first, second, k_text = t.split(":")
            result = (s.count(first) - s.count(second)) % int(k_text) == 0
        elif lt == "SAME_AFFIXES":
            k, least = (int(x) for x in t.split(":"))
            result = len(s) >= least and s[:k] == s[len(s) - k:]
        elif lt == "OCCURS_WITHIN":
            pattern, low, high = t.split(":")
            result = any(s.startswith(pattern, i) and i >= int(low) and len(s) - i - len(pattern) <= int(high)
                         for i in range(len(s)))
        elif lt == "COUNT_COMPARE":
            comparison = counts.decode(t)
            tally = {symbol: s.count(symbol) for symbol in spec.alphabet}
            other = comparison.right.value(tally) if comparison.right else comparison.number
            result = counts.holds(comparison, comparison.left.value(tally), other)
        elif lt == "SUM_MOD":
            r, k = (int(x) for x in t.split(":"))
            digit = self._digits(spec.alphabet)
            result = sum(digit[ch] for ch in s) % k == r
        elif lt == "SAME_ENDS":
            result = bool(s) and s[0] == s[-1]
        elif lt == "BLOCKS":
            # Python's own matcher, so this does not share the stepping above
            pattern = "".join(
                f"(?:{b.word}){{{b.low}}}(?:(?:{b.word}){{{b.step}}})"
                + ("*" if b.high is None else f"{{0,{(b.high - b.low) // b.step}}}")
                for b in blocks.decode(t))
            result = re.fullmatch(pattern, s) is not None
        elif lt == "SHORT_PALINDROME":
            result = len(s) <= int(t) and all(s[i] == s[-1 - i] for i in range(len(s) // 2))
        elif lt == "VALUE_MOD":
            r, k = (int(x) for x in t.split(":"))
            base, digit = self._radix(spec.alphabet)
            num = 0
            for ch in s:
                num = num * base + digit[ch]
            result = num % k == r
        elif lt in ("SYMBOL_AT", "SYMBOL_AT_END"):
            place, symbol = t.split(":")
            n = int(place)
            result = len(s) >= n and s[n - 1 if lt == "SYMBOL_AT" else -n] == symbol
        elif lt in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):
            pattern, number = t.split(":")
            found = sum(s.startswith(pattern, i) for i in range(len(s)))
            result = found >= int(number) if lt == "MIN_OCCURRENCES" else found <= int(number)
        elif lt in ("PRODUCT_EVEN", "PRODUCT_ODD"):
            even = self._even_symbols(spec.alphabet)
            result = any(ch in even for ch in s) == (lt == "PRODUCT_EVEN")
        elif lt == "ODD_COUNT":
            try:
                result = s.count(t) % 2 != 0
            except (TypeError, AttributeError):
                result = False
        elif lt == "EVEN_COUNT":
            try:
                result = s.count(t) % 2 == 0
            except (TypeError, AttributeError):
                result = False
        else:
            logger.debug(f"Unknown logic type: {lt}")
            result = False

        if debug:
            logger.debug(f"Eval: {lt} ('{t}') on '{s}' -> {result}")
        return result
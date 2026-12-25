"""The architect: builds the DFA for a LogicSpec and combines them, within size limits."""
import logging
from typing import Any, Dict, List, Optional

from . import blocks, counts
from .dfa_builders import (
    build_count_mod_k_dfa,
    build_divisible_by_dfa,
    build_exact_length_dfa,
    build_length_mod_k_dfa,
    build_max_count_dfa,
    build_max_length_dfa,
    build_min_count_dfa,
    build_min_length_dfa,
    build_no_consecutive_dfa,
    build_product_even_dfa,
    build_count_compare_dfa,
    build_occurs_within_dfa,
    build_same_affixes_dfa,
    build_count_difference_dfa,
    build_digit_sum_dfa,
    build_short_palindrome_dfa,
    build_blocks_dfa,
    build_followed_by_dfa,
    build_not_before_dfa,
    build_occurrences_dfa,
    build_same_ends_dfa,
    build_starts_with_dfa,
    build_symbol_at_dfa,
    build_symbol_at_end_dfa,
    build_value_bound_dfa,
    build_value_mod_dfa,
    build_substring_dfa,
)
from .limits import MAX_PRODUCT_CELLS, PromptError, check_spec
from .models import DFA, LogicSpec
from .product import ProductConstructionEngine
from .validator import DeterministicValidator

logger = logging.getLogger(__name__)

# Condition types that have a deterministic builder.
BUILDABLE_TYPES = frozenset({
    "STARTS_WITH", "NOT_STARTS_WITH", "ENDS_WITH", "NOT_ENDS_WITH", "CONTAINS", "NOT_CONTAINS",
    "NO_CONSECUTIVE", "EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH", "LENGTH_MOD", "COUNT_MOD",
    "EVEN_COUNT", "ODD_COUNT", "MIN_COUNT", "MAX_COUNT", "DIVISIBLE_BY", "NOT_DIVISIBLE_BY",
    "EVEN_NUMBER", "PRODUCT_EVEN", "PRODUCT_ODD",
    "VALUE_MOD", "SYMBOL_AT", "SYMBOL_AT_END", "MIN_OCCURRENCES", "MAX_OCCURRENCES",
    "SAME_ENDS", "SHORT_PALINDROME", "BLOCKS", "COUNT_COMPARE",
    "SAME_AFFIXES", "OCCURS_WITHIN",
    "FOLLOWED_BY", "NOT_BEFORE", "VALUE_MIN", "VALUE_MAX", "COUNT_DIFF_MOD", "SUM_MOD",
})


def flatten_children(spec: LogicSpec) -> List[LogicSpec]:
    """
    Flatten nested children of the same operator (AND/OR) to create an N-ary list.
    """
    if not getattr(spec, "children", None):
        return []
    result = []
    for child in spec.children:
        if child.logic_type == spec.logic_type and getattr(child, "children", None):
            result.extend(flatten_children(child))
        else:
            result.append(child)
    return result


def _counter_of(spec: LogicSpec) -> Optional[str]:
    """
    The single quantity a condition counts ("LENGTH", or one symbol), if it is
    only a matter of bounds on that quantity.
    """
    if spec.logic_type in ("EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH"):
        return "LENGTH"
    if spec.logic_type in ("MIN_COUNT", "MAX_COUNT"):
        return "COUNT " + (spec.target or "").split(":")[0]
    if spec.logic_type in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):
        return "OCCURRENCES " + (spec.target or "").split(":")[0]
    if spec.logic_type in ("VALUE_MIN", "VALUE_MAX"):
        return "VALUE"
    counters = {_counter_of(child) for child in spec.children}
    return counters.pop() if len(counters) == 1 else None


def _product_estimate(specs: List[LogicSpec]) -> int:
    """
    States needed to combine the conditions. Several bounds on one quantity share
    one counter, so they cost as much as the largest of them, not their product.
    """
    counters: Dict[str, int] = {}
    total = 1
    for spec in specs:
        size = max(1, estimate_states_for_spec(spec))
        counter = _counter_of(spec)
        if counter:
            counters[counter] = max(size, counters.get(counter, 1))
        else:
            total *= size
        if total > 1_000_000:
            return total
    for size in counters.values():
        total *= size
    return total


def estimate_states_for_spec(spec: LogicSpec) -> int:
    """
    Heuristic estimator of states required for atomic specs.
    Used for product-size pre-checks (upper bound estimation).
    """
    lt = getattr(spec, "logic_type", "")
    t = getattr(spec, "target", "")
    if lt in ("AND", "OR"):
        return _product_estimate(spec.children)
    if lt == "NOT":
        return max(2, estimate_states_for_spec(spec.children[0]) if spec.children else 2)
    if lt in ("STARTS_WITH", "NOT_STARTS_WITH", "ENDS_WITH", "NOT_ENDS_WITH", "CONTAINS", "NOT_CONTAINS"):
        return (len(t) + 1) if t else 3
    if lt == "NO_CONSECUTIVE":
        return 2 * len(t or "1") + 1
    if lt in ("EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH", "MIN_COUNT", "MAX_COUNT"):
        try:
            return int(t.rsplit(":", 1)[-1]) + 2
        except (ValueError, TypeError, AttributeError):
            return 10
    if lt in ("DIVISIBLE_BY", "NOT_DIVISIBLE_BY"):
        try:
            return max(2, int(t))
        except (ValueError, TypeError):
            return 10
    if lt in ("LENGTH_MOD",):
        try:
            k = int(t.split(":")[-1])
            return max(2, k)
        except (ValueError, TypeError, IndexError):
            return 10
    if lt == "COUNT_MOD":
        try:
            k = int(t.split(":")[-1])
            return max(2, k)
        except (ValueError, TypeError, IndexError):
            return 10
    if lt == "PRODUCT_EVEN":
        return 2
    if lt == "SAME_ENDS":
        return 1 + 2 * len(spec.alphabet)
    if lt == "BLOCKS":
        return len(build_blocks_dfa(spec.alphabet, blocks.decode(t))["states"])
    if lt == "SHORT_PALINDROME":  # its size has no short formula; building it is cheap within the limit
        return len(build_short_palindrome_dfa(spec.alphabet, int(t))["states"])
    if lt == "FOLLOWED_BY":
        return len(t) + 1
    if lt == "NOT_BEFORE":
        return 3
    if lt in ("VALUE_MIN", "VALUE_MAX"):
        return int(t) + 2
    if lt == "SAME_AFFIXES":  # as with blocks, building it is cheap within the limit
        k, least = (int(part) for part in t.split(":"))
        return len(build_same_affixes_dfa(spec.alphabet, k, least)["states"])
    if lt == "OCCURS_WITHIN":
        pattern, before, after = t.split(":")
        return (int(before) + len(pattern) + 1) * len(pattern) * (int(after) + 2)
    if lt == "COUNT_COMPARE":
        comparison = counts.decode(t)
        return comparison.left.modulus * (comparison.right.modulus if comparison.right else 1)
    if lt in ("COUNT_DIFF_MOD", "SUM_MOD"):
        return max(2, int(t.split(":")[-1]))
    if lt == "VALUE_MOD":
        return max(2, int(t.split(":")[-1]))
    if lt == "SYMBOL_AT":
        return int(t.split(":")[0]) + 2
    if lt == "SYMBOL_AT_END":
        return 1 << int(t.split(":")[0])
    if lt in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):
        pattern, count = t.split(":")
        return len(pattern) * (int(count) + 1) + 1
    if lt in ("EVEN_COUNT", "ODD_COUNT"):
        return 2
    return 10


class ArchitectAgent:
    def __init__(self, model_name: str, max_product_states: int = 2000):
        self.model_name = model_name
        self.max_product_states = max_product_states
        self.product_engine = ProductConstructionEngine()

    def _propagate_alphabet_down(self, spec: LogicSpec, alphabet: List[str]) -> None:
        """
        Recursively propagate a unified alphabet DOWN to all children.
        This ensures all partial DFAs use the same symbol set, preventing
        alphabet mismatch crashes in ProductConstructionEngine.
        """
        spec.alphabet = alphabet
        if hasattr(spec, 'children') and spec.children:
            for child in spec.children:
                self._propagate_alphabet_down(child, alphabet)

    def _construct(self, logic_type: str, target: str, alphabet: List[str]) -> Dict[str, Any]:
        """Run the builder for one condition. Raises ValueError if it cannot be built."""
        t = target or ""

        if logic_type == "STARTS_WITH":
            return build_starts_with_dfa(alphabet, t)
        if logic_type == "CONTAINS":
            return build_substring_dfa(alphabet, t)
        if logic_type == "ENDS_WITH":
            return build_substring_dfa(alphabet, t, match_at_end_only=True)
        if logic_type == "NO_CONSECUTIVE":
            return build_no_consecutive_dfa(alphabet, t)
        if logic_type == "EXACT_LENGTH":
            return build_exact_length_dfa(alphabet, int(t))
        if logic_type == "MIN_LENGTH":
            return build_min_length_dfa(alphabet, int(t))
        if logic_type == "MAX_LENGTH":
            return build_max_length_dfa(alphabet, int(t))
        if logic_type == "LENGTH_MOD":  # "r:k"
            r_str, k_str = t.split(":")
            return build_length_mod_k_dfa(alphabet, int(k_str), int(r_str))
        if logic_type == "COUNT_MOD":  # "symbol:r:k"
            sym, r_str, k_str = t.split(":")
            return build_count_mod_k_dfa(alphabet, sym, int(k_str), int(r_str))
        if logic_type in ("EVEN_COUNT", "ODD_COUNT"):
            if not t:
                raise ValueError("The symbol to count is missing.")
            return build_count_mod_k_dfa(alphabet, t, k=2, r=int(logic_type == "ODD_COUNT"))
        if logic_type in ("MIN_COUNT", "MAX_COUNT"):  # "symbol:n"
            symbol, count_str = t.split(":")
            builder = build_min_count_dfa if logic_type == "MIN_COUNT" else build_max_count_dfa
            return builder(alphabet, symbol, int(count_str))
        if logic_type in ("DIVISIBLE_BY", "EVEN_NUMBER"):
            # The builder reads the i-th symbol as the digit i; refuse other readings.
            base, digit = DeterministicValidator._radix(alphabet)
            if base != len(alphabet) or any(digit[sym] != i for i, sym in enumerate(alphabet)):
                raise ValueError("Divisibility needs a number base: binary, ternary, octal, decimal or hexadecimal digits.")
            return build_divisible_by_dfa(alphabet, 2 if logic_type == "EVEN_NUMBER" else int(t))
        if logic_type == "PRODUCT_EVEN":
            return build_product_even_dfa(alphabet)
        if logic_type == "SAME_ENDS":
            return build_same_ends_dfa(alphabet)
        if logic_type == "SHORT_PALINDROME":
            return build_short_palindrome_dfa(alphabet, int(t))
        if logic_type == "BLOCKS":
            raw = build_blocks_dfa(alphabet, blocks.decode(t))
            return self.product_engine.minimize(DFA(**raw)).model_dump()
        if logic_type == "SAME_AFFIXES":
            k, least = (int(part) for part in t.split(":"))
            raw = build_same_affixes_dfa(alphabet, k, least)
            return self.product_engine.minimize(DFA(**raw)).model_dump()
        if logic_type == "OCCURS_WITHIN":  # "pattern:before:after"
            pattern, before, after = t.split(":")
            raw = build_occurs_within_dfa(alphabet, pattern, int(before), int(after))
            return self.product_engine.minimize(DFA(**raw)).model_dump()
        if logic_type == "COUNT_COMPARE":
            raw = build_count_compare_dfa(alphabet, counts.decode(t))
            return self.product_engine.minimize(DFA(**raw)).model_dump()
        if logic_type == "FOLLOWED_BY":  # "first:then"
            first, then = t.split(":")
            return build_followed_by_dfa(alphabet, first, then)
        if logic_type == "NOT_BEFORE":  # "first:second"
            first, second = t.split(":")
            return build_not_before_dfa(alphabet, first, second)
        if logic_type == "COUNT_DIFF_MOD":  # "first:second:k"
            first, second, k_str = t.split(":")
            return build_count_difference_dfa(alphabet, first, second, int(k_str))
        if logic_type in ("VALUE_MIN", "VALUE_MAX", "SUM_MOD"):
            # these read the i-th symbol as the digit i
            if logic_type == "SUM_MOD":  # "r:k"; a sum needs digits, not a number base
                DeterministicValidator._digits(alphabet)
                r_str, k_str = t.split(":")
                return build_digit_sum_dfa(alphabet, int(k_str), int(r_str))
            base, digit = DeterministicValidator._radix(alphabet)
            if base != len(alphabet) or any(digit[sym] != i for i, sym in enumerate(alphabet)):
                raise ValueError("A number needs a base: binary, ternary, octal, decimal or hexadecimal.")
            return build_value_bound_dfa(alphabet, int(t), logic_type == "VALUE_MIN")
        if logic_type == "VALUE_MOD":  # "r:k"
            r_str, k_str = t.split(":")
            base, digit = DeterministicValidator._radix(alphabet)
            if base != len(alphabet) or any(digit[sym] != i for i, sym in enumerate(alphabet)):
                raise ValueError("A remainder needs a number base: binary, ternary, octal, decimal or hexadecimal.")
            return build_value_mod_dfa(alphabet, int(k_str), int(r_str))
        if logic_type in ("SYMBOL_AT", "SYMBOL_AT_END"):  # "n:symbol"
            place, symbol = t.split(":")
            at_builder = build_symbol_at_dfa if logic_type == "SYMBOL_AT" else build_symbol_at_end_dfa
            return at_builder(alphabet, int(place), symbol)
        if logic_type in ("MIN_OCCURRENCES", "MAX_OCCURRENCES"):  # "pattern:n"
            pattern, times = t.split(":")
            return build_occurrences_dfa(alphabet, pattern, int(times), logic_type == "MIN_OCCURRENCES")

        # Complements
        positive = {
            "NOT_STARTS_WITH": "STARTS_WITH", "NOT_ENDS_WITH": "ENDS_WITH", "NOT_CONTAINS": "CONTAINS",
            "NOT_DIVISIBLE_BY": "DIVISIBLE_BY", "PRODUCT_ODD": "PRODUCT_EVEN",
        }.get(logic_type)
        if positive:
            inner = DFA(**self._construct(positive, t, alphabet))
            return self.product_engine.invert(inner).model_dump()

        raise ValueError(f"Unsupported condition: {logic_type}")

    def design(self, spec: LogicSpec) -> DFA:
        """
        Design a DFA from a LogicSpec. Handles composite (AND/OR/NOT) and atomic specs.

        For composite operations, the unified alphabet is propagated down
        to all children before building them to maintain consistent symbol spaces.

        Raises ValueError if the spec is over a size limit or cannot be built.
        """
        check_spec(spec)

        if spec.logic_type == "NOT":
            # Propagate parent's alphabet to child before building
            self._propagate_alphabet_down(spec.children[0], spec.alphabet or ['0', '1'])
            return self.product_engine.invert(self.design(spec.children[0]))

        if spec.logic_type in ["AND", "OR"]:
            # Propagate unified alphabet down to all children first so all partial DFAs share the same symbol space
            full_alphabet = spec.alphabet or ['0', '1']

            # Force all direct children to inherit the unified alphabet
            for child in spec.children:
                self._propagate_alphabet_down(child, full_alphabet)

            # Flatten children (LogicSpec objects)
            flat = flatten_children(spec)

            # Estimate growth
            estimated = _product_estimate(flat)
            if estimated > self.max_product_states:
                raise PromptError(f"Product size estimate too large: {estimated} states (threshold={self.max_product_states})")
            if estimated * len(full_alphabet) > MAX_PRODUCT_CELLS:
                raise PromptError(f"Product size estimate too large: {estimated} states over "
                                 f"{len(full_alphabet)} symbols. Use fewer conditions or smaller numbers.")

            # Build DFAs for children, combining small first (optimization)
            child_dfas = sorted((self.design(c) for c in flat), key=lambda d: len(d.states))
            current = child_dfas[0]
            for nxt in child_dfas[1:]:
                current = self.product_engine.combine(current, nxt, spec.logic_type)
                if len(current.states) > self.max_product_states:
                    raise PromptError(f"Product is too large: {len(current.states)} states "
                                     f"(threshold={self.max_product_states})")

            return current

        alphabet_tuple = tuple(sorted(spec.alphabet)) or ('0', '1')
        target = spec.target or ""

        if spec.logic_type not in BUILDABLE_TYPES:
            raise ValueError(f"Unsupported condition: {spec.logic_type}")
        logger.info(f"[Architect] Design atomic: logic_type={spec.logic_type}, target={target[:30]}")
        return DFA(**self._construct(spec.logic_type, target, list(alphabet_tuple)))

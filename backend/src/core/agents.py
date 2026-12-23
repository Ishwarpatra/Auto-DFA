import os
import json
import re
import logging
import hashlib
from typing import List, Dict, Optional, Tuple, Any
import diskcache as dc

from .limits import MAX_PRODUCT_CELLS, PromptError, check_spec
from .models import LogicSpec, DFA
from .prompt_parser import NotUnderstood, parse_prompt
from .validator import DeterministicValidator

logger = logging.getLogger(__name__)

# Condition types that have a deterministic builder.
BUILDABLE_TYPES = frozenset({
    "STARTS_WITH", "NOT_STARTS_WITH", "ENDS_WITH", "NOT_ENDS_WITH", "CONTAINS", "NOT_CONTAINS",
    "NO_CONSECUTIVE", "EXACT_LENGTH", "MIN_LENGTH", "MAX_LENGTH", "LENGTH_MOD", "COUNT_MOD",
    "EVEN_COUNT", "ODD_COUNT", "MIN_COUNT", "MAX_COUNT", "DIVISIBLE_BY", "NOT_DIVISIBLE_BY",
    "EVEN_NUMBER", "PRODUCT_EVEN", "PRODUCT_ODD",
})


def _code_version() -> str:
    """Hash of the code that builds DFAs, so cached results expire when it changes."""
    digest = hashlib.sha256()
    for name in ("agents.py", "models.py", "product.py"):
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), name), "rb") as source:
            digest.update(source.read())
    return digest.hexdigest()[:16]


CODE_VERSION = _code_version()


class BaseAgent:
    def __init__(self, model_name: str):
        self.model_name = model_name

    def call_ollama(self, system_prompt: str, user_prompt: str) -> Optional[str]:
        """
        Placeholder for LLM call. Returns None in environments where LLM is not set up.
        In your deployment replace this with actual Ollama/LLM call.
        """
        logger.debug("[BaseAgent] call_ollama stub called.")
        return None


# --- Small parsing and utility helpers (used by AnalystAgent) ---


def split_top_level(expr: str, sep: str) -> List[str]:
    """
    Split expr by sep at top-level while ignoring separators inside quotes or parentheses.
    """
    parts = []
    buf = []
    depth: int = 0
    in_quote: bool = False
    quote_char: Optional[str] = None
    i: int = 0
    L: int = len(expr)
    while i < L:
        ch: str = expr[i]
        if ch in ('"', "'"):
            if in_quote and ch == quote_char:
                in_quote = False
                quote_char = None
            elif not in_quote:
                in_quote = True
                quote_char = ch
            buf.append(ch)
            i += 1
            continue
        if not in_quote:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth = max(0, depth - 1)
            # check sep
            if depth == 0 and expr[i:i + len(sep)].lower() == sep:
                parts.append(''.join(buf).strip())
                buf = []
                i += len(sep)
                continue
        buf.append(ch)
        i += 1
    if buf:
        parts.append(''.join(buf).strip())
    return [p for p in parts if p]


def unify_alphabets_for_spec(spec: LogicSpec) -> List[str]:
    """
    Recursively unify alphabets from children and set spec.alphabet.
    Returns unified alphabet list.
    """
    if not getattr(spec, "children", None):
        if getattr(spec, "alphabet", None):
            return spec.alphabet
        return ['0', '1']
    merged = []
    for child in spec.children:
        child_alpha = unify_alphabets_for_spec(child)
        for s in child_alpha:
            if s not in merged:
                merged.append(s)
    # basic policy: if merged is length 1 and single-letter, assume pair (single, paired)
    if len(merged) == 1:
        single = merged[0]
        pair = 'b' if single.isalpha() else '1'
        merged = [single, pair]
    # attach to spec
    spec.alphabet = merged
    # add a reasoning note if union ambiguous
    if hasattr(spec, "reasoning"):
        spec.reasoning = (spec.reasoning or "") + f" [Alphabet unified to {merged}]"
    return merged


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
    if lt in ("EVEN_COUNT", "ODD_COUNT"):
        return 2
    return 10


# --- DFA builders for atomic specs (these return dicts convertible to DFA model) ---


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


def build_substring_dfa(alphabet: List[str], pattern: str, match_at_end_only: bool = False, sink_on_full: bool = False) -> Dict[str, Any]:
    """
    Build a DFA that matches strings containing the given pattern.
    
    - match_at_end_only=True: for ENDS_WITH (only accept if pattern is at end)
    - sink_on_full=True: for NOT_CONTAINS (trap on match, for later inversion)
    - Default (both False): for CONTAINS (accept and stay accepted once pattern found)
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

    # Determine states needed
    if sink_on_full:
        # For NOT_CONTAINS: q0..q{m-1} (matching), q{m} (matched=sink=reject)
        total_states = m + 1
    else:
        # q0..q{m} where q{m} is accept
        total_states = m + 1
    
    states = [f"q{i}" for i in range(total_states)]
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}
    accept_state = f"q{m}"
    
    # Build transitions
    for j in range(total_states):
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
                    # For CONTAINS / NOT_CONTAINS with sink_on_full:
                    # Once matched, stay in this state (trap)
                    transitions[name][sym] = name
            else:
                ns = next_len(j, sym)
                transitions[name][sym] = f"q{ns}"
    
    # Determine accept states
    if match_at_end_only:
        # ENDS_WITH: only accept when we've matched the pattern AND are at end
        accept_states = [accept_state]
    elif sink_on_full:
        # NOT_CONTAINS: accept all EXCEPT match state (caller will invert)
        # Actually for not_contains, we accept states where pattern NOT matched
        accept_states = [f"q{i}" for i in range(m)]  # q0..q{m-1}
    else:
        # CONTAINS: accept once pattern is found (q{m} and stay there)
        accept_states = [accept_state]
    
    return {
        "states": states,
        "alphabet": alphabet,
        "start_state": "q0",
        "accept_states": accept_states,
        "transitions": transitions
    }


def build_not_contains_dfa(alphabet: List[str], pattern: str) -> Dict[str, Any]:
    # build substring dfa with match sink; accept all non-sink states
    return build_substring_dfa(alphabet, pattern, sink_on_full=True)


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
    transitions: Dict[str, Dict[str, str]] = {s: {} for s in states}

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


# --- AnalystAgent: tries local fast composite parse before falling back to LLM ---


class AnalystAgent(BaseAgent):
    def __init__(self, model_name: str):
        super().__init__(model_name)

    def analyze(self, user_prompt: str) -> LogicSpec:
        """
        Turn a request into a LogicSpec.

        Raises ValueError, with a message safe to show the user, when the request
        is not fully understood, cannot be answered or is over a size limit.
        Never guesses.
        """
        logger.info("[Analyst] Analyzing request: %r", user_prompt)
        try:
            return parse_prompt(user_prompt)
        except NotUnderstood:
            # A language model may offer a reading, if one is configured. It is
            # marked unverified, so it is never reported as valid.
            system_prompt = "You are a Logic Specialist. Output a JSON LogicSpec object with fields: logic_type, target, children (list)."
            resp = self.call_ollama(system_prompt, user_prompt)
            if resp:
                try:
                    cleaned = resp.replace("```json", "").replace("```", "").strip()
                    data = json.loads(cleaned)
                    # Normalize keys if needed
                    if "type" in data and "logic_type" not in data:
                        data["logic_type"] = data.pop("type")
                    if "constraints" in data and "children" not in data:
                        data["children"] = data.pop("constraints")
                    spec = LogicSpec(**data)
                    unify_alphabets_for_spec(spec)
                    spec.unverified = True
                    return spec
                except Exception as e:
                    logger.warning(f"[Analyst] LLM parse failed: {e}")
            raise


# --- ArchitectAgent: builds DFAs, supports N-ary combine with size checks ---


class ArchitectAgent(BaseAgent):
    def __init__(self, model_name: str, max_product_states: int = 2000):
        super().__init__(model_name)
        self.max_product_states = max_product_states
        # Initialize persistent cache with concurrency-safe settings
        import os
        # Use absolute path for persistent cache to support multiprocessing worker spawns
        cache_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '.cache'))
        os.makedirs(cache_dir, exist_ok=True)
        # Configure diskcache with WAL mode for safe concurrent reads and writes:
        # timeout=60: Wait up to 60 seconds for lock acquisition
        # sqlite_journal_mode="wal": Enable Write-Ahead Logging
        # sqlite_synchronous=1 (NORMAL): Balance safety and performance
        self.cache = dc.Cache(
            directory=cache_dir,
            timeout=60,
            sqlite_journal_mode="wal",
            sqlite_synchronous=1,
        )
        # Track cache telemetry counters
        self.cache_hits = 0
        self.cache_misses = 0

        # product_engine and repair_engine are expected to be available in your repo
        # If you have ProductConstructionEngine import it; here we assume product_engine has combine/invert
        try:
            from .product import ProductConstructionEngine
            self.product_engine = ProductConstructionEngine()
        except Exception:
            # Define a minimal placeholder that raises if used
            class _PE:
                def combine(self, a, b, op): raise NotImplementedError("Product engine not available")
                def invert(self, a): raise NotImplementedError("Product engine not available")
            self.product_engine = _PE()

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

    def _get_atomic_spec_hash(self, logic_type: str, target: str, alphabet_tuple: tuple) -> str:
        """
        Generate a hash for atomic operation parameters.
        """
        params_tuple = (CODE_VERSION, logic_type, target, alphabet_tuple)
        return hashlib.sha256(str(params_tuple).encode()).hexdigest()

    def _get_cached_atomic_dfa(self, logic_type: str, target: str, alphabet_tuple: tuple) -> Optional[tuple]:
        """
        Retrieve cached atomic DFA from persistent cache.
        Tracks hit/miss statistics for telemetry.
        Uses JSON serialization for reliable disk storage.
        """
        import json
        cache_key = self._get_atomic_spec_hash(logic_type, target, alphabet_tuple)
        try:
            raw_data = self.cache.get(cache_key)
            if raw_data is None:
                self.cache_misses += 1
                logger.info(f"[Cache] Miss: logic_type={logic_type}, target={target[:30]}, hits={self.cache_hits}, misses={self.cache_misses}")
                return None

            # Deserialize JSON string back to tuple
            dfa_dict = json.loads(raw_data)
            result = tuple(dfa_dict.items())

            # Track cache hit for telemetry
            self.cache_hits += 1
            logger.info(f"[Cache] Hit: logic_type={logic_type}, target={target[:30]}, hits={self.cache_hits}, misses={self.cache_misses}")
            return result
        except Exception as e:
            logger.warning(f"[Cache] Get failed: logic_type={logic_type}, error={e}")
            self.cache_misses += 1
            return None

    def _set_cached_atomic_dfa(self, logic_type: str, target: str, alphabet_tuple: tuple, dfa_tuple: tuple) -> None:
        """
        Store atomic DFA in persistent cache.
        Uses JSON serialization for reliable disk storage.
        Raises RuntimeError on cache write failure to expose serialization issues.
        """
        cache_key = self._get_atomic_spec_hash(logic_type, target, alphabet_tuple)
        try:
            dfa_dict = dict(dfa_tuple)
            json_data = json.dumps(dfa_dict)
            result = self.cache.set(cache_key, json_data, expire=3600 * 24 * 30)
            logger.info(f"[Cache] Write success: logic_type={logic_type}, target={target[:30]}, result={result}")
        except Exception as e:
            raise RuntimeError(f"CACHE WRITE FAILED for {logic_type}({target[:30]}): {e}")

    def get_cache_stats(self) -> Dict[str, Any]:
        """
        Get cache statistics for monitoring and debugging.
        Returns hit/miss counts and total cached entries.
        """
        try:
            # diskcache doesn't have direct hit/miss tracking like lru_cache
            # but we can get total entries and size
            total_entries = len(self.cache)
            total_size = self.cache.volume()
            return {
                "total_entries": total_entries,
                "total_size_bytes": total_size,
                "cache_directory": self.cache.directory,
            }
        except Exception as e:
            return {
                "error": str(e),
                "total_entries": 0,
                "total_size_bytes": 0,
            }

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
                raise ValueError("Divisibility needs a number base: binary, ternary, decimal or hexadecimal digits.")
            return build_divisible_by_dfa(alphabet, 2 if logic_type == "EVEN_NUMBER" else int(t))
        if logic_type == "PRODUCT_EVEN":
            return build_product_even_dfa(alphabet)

        # Complements
        positive = {
            "NOT_STARTS_WITH": "STARTS_WITH", "NOT_ENDS_WITH": "ENDS_WITH", "NOT_CONTAINS": "CONTAINS",
            "NOT_DIVISIBLE_BY": "DIVISIBLE_BY", "PRODUCT_ODD": "PRODUCT_EVEN",
        }.get(logic_type)
        if positive:
            inner = DFA(**self._construct(positive, t, alphabet))
            return self.product_engine.invert(inner).model_dump()

        raise ValueError(f"Unsupported condition: {logic_type}")

    def _build_atomic_dfa(self, logic_type: str, target: str, alphabet: List[str]) -> tuple:
        """
        Build an atomic DFA as a tuple of items, the form that is cached.
        A failed build raises, so that nothing wrong is ever cached.
        """
        return tuple(self._construct(logic_type, target, alphabet).items())

    def design(self, spec: LogicSpec) -> DFA:
        """
        Design a DFA from a LogicSpec. Handles composite (AND/OR/NOT) and atomic specs.
        Uses persistent diskcache to avoid recomputing the same atomic DFA multiple times.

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

        if spec.logic_type in BUILDABLE_TYPES:
            logger.info(f"[Architect] Design atomic: logic_type={spec.logic_type}, target={target[:30]}")
            cached_result = self._get_cached_atomic_dfa(spec.logic_type, target, alphabet_tuple)
            if cached_result is not None:
                return DFA(**dict(cached_result))
            try:
                result_tuple = self._build_atomic_dfa(spec.logic_type, target, list(alphabet_tuple))
                self._set_cached_atomic_dfa(spec.logic_type, target, alphabet_tuple, result_tuple)
                return DFA(**dict(result_tuple))
            except ValueError:
                raise
            except Exception as e:
                logger.warning(f"[Architect] Cache write or build failed, building directly: {e}")
            return DFA(**self._construct(spec.logic_type, target, list(alphabet_tuple)))

        # No builder for this type: ask the LLM. The validator will not call it valid.
        system_prompt = ("You are a DFA architect. Return a JSON object describing a DFA with keys: "
                         "states, start_state, accept_states, transitions. Do NOT include commentary.")
        resp = self.call_ollama(system_prompt, f"Design DFA for: {spec.logic_type} {target}")
        if resp:
            try:
                cleaned = resp.replace("```json", "").replace("```", "").strip()
                return DFA(**json.loads(cleaned))
            except Exception as e:
                logger.warning(f"[Architect] LLM DFA parse failed: {e}")

        raise ValueError(f"Unsupported condition: {spec.logic_type}")


class VisionAgent:
    """
    Vision-Language Agent that reads a DFA diagram image (base64)
    and produces a mathematically valid Pydantic DFA instance.
    """

    def __init__(self, model: Optional[str] = None, providers: Optional[List[Any]] = None):
        self.model_override = model
        self.providers = list(providers) if providers is not None else []

        if not self.providers:
            # Auto-discover configured vision providers
            gemini_key = os.environ.get("GEMINI_API_KEY")
            if gemini_key:
                try:
                    from .providers import GeminiProvider
                    self.providers.append(GeminiProvider(gemini_key.strip('"\' ')))
                except Exception as e:
                    logger.warning(f"[VisionAgent] Failed to init GeminiProvider: {e}")

            or_key = os.environ.get("OPENROUTER_API_KEY")
            if or_key:
                try:
                    from .providers import OpenRouterProvider
                    self.providers.append(OpenRouterProvider(or_key.strip('"\' ')))
                except Exception as e:
                    logger.warning(f"[VisionAgent] Failed to init OpenRouterProvider: {e}")

        self.system_prompt = (
            "You are a specialist in automata theory.\n"
            "Read the provided image of a DFA state diagram and output its formal representation in JSON format.\n"
            "The JSON must strictly follow this structure:\n"
            "{\n"
            '    "states": ["q0", "q1", ...],\n'
            '    "alphabet": ["0", "1", ...],\n'
            '    "transitions": {\n'
            '        "q0": {"0": "q0", "1": "q1"},\n'
            "        ...\n"
            "    },\n"
            '    "start_state": "q0",\n'
            '    "accept_states": ["q1", ...]\n'
            "}\n"
            "Only output the JSON string, no other text."
        )

    def process_image(self, base64_image: str) -> DFA:
        """
        Process a base64 encoded DFA image, query VLM, parse into DFA Pydantic model,
        and validate structural integrity.
        """
        if not base64_image:
            raise ValueError("Empty image data provided.")

        last_error = None
        for provider in self.providers:
            models = [self.model_override] if self.model_override else provider.get_models()
            for model_name in models:
                try:
                    dfa_data = provider.call(
                        model_name, self.system_prompt, "Parse this DFA diagram.", base64_image
                    )
                    if isinstance(dfa_data, str):
                        cleaned = dfa_data.replace("```json", "").replace("```", "").strip()
                        dfa_data = json.loads(cleaned)

                    dfa = DFA(**dfa_data)
                    is_valid, msg = DeterministicValidator.validate_structure(dfa)
                    if not is_valid:
                        raise ValueError(f"DFA structural validation failed: {msg}")
                    return dfa
                except Exception as e:
                    last_error = e
                    logger.warning(
                        f"[VisionAgent] provider={provider.__class__.__name__} model={model_name} failed: {e}"
                    )

        if last_error:
            raise ValueError(f"Vision processing failed across all providers: {last_error}")
        raise ValueError(
            "No vision providers configured or available (set GEMINI_API_KEY or OPENROUTER_API_KEY)."
        )


class DescriberAgent:
    """
    Agent that reads a validated DFA and its Right-Linear Regular Grammar
    and translates them into a single-sentence natural language description.
    """

    def __init__(self, model: Optional[str] = None, providers: Optional[List[Any]] = None):
        self.model_override = model
        self.providers = list(providers) if providers is not None else []

        if not self.providers:
            gemini_key = os.environ.get("GEMINI_API_KEY")
            if gemini_key:
                try:
                    from .providers import GeminiProvider
                    self.providers.append(GeminiProvider(gemini_key.strip('"\' ')))
                except Exception as e:
                    logger.warning(f"[DescriberAgent] Failed to init GeminiProvider: {e}")
            or_key = os.environ.get("OPENROUTER_API_KEY")
            if or_key:
                try:
                    from .providers import OpenRouterProvider
                    self.providers.append(OpenRouterProvider(or_key.strip('"\' ')))
                except Exception as e:
                    logger.warning(f"[DescriberAgent] Failed to init OpenRouterProvider: {e}")

        self.system_prompt = (
            "You are an expert computer scientist. Read the following DFA state machine "
            "and its associated Regular Grammar. In exactly one clear sentence, describe the language it accepts."
        )

    def describe(self, dfa: DFA, grammar: Dict[str, List[str]]) -> str:
        """
        Generate a single-sentence natural language description of the language.
        """
        prompt = (
            f"DFA Structure:\n"
            f"States: {dfa.states}\n"
            f"Alphabet: {dfa.alphabet}\n"
            f"Transitions: {dfa.transitions}\n"
            f"Start State: {dfa.start_state}\n"
            f"Accept States: {dfa.accept_states}\n\n"
            f"Regular Grammar:\n"
            f"{json.dumps(grammar, indent=2)}"
        )

        last_error = None
        for provider in self.providers:
            models = [self.model_override] if self.model_override else provider.get_models()
            for model_name in models:
                try:
                    empty_b64 = (
                        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
                    )
                    res = provider.call(model_name, self.system_prompt, prompt, empty_b64)
                    if isinstance(res, dict):
                        if "description" in res:
                            return str(res["description"])
                        if "sentence" in res:
                            return str(res["sentence"])
                        for v in res.values():
                            if isinstance(v, str) and len(v) > 5:
                                return v
                        return json.dumps(res)
                    if isinstance(res, str) and res.strip():
                        return res.strip()
                except Exception as e:
                    last_error = e
                    logger.warning(f"[DescriberAgent] Provider call failed: {e}")

        return self._heuristic_describe(dfa, grammar)

    def _heuristic_describe(self, dfa: DFA, grammar: Dict[str, List[str]]) -> str:
        """Deterministic description fallback based on automaton properties."""
        if not dfa.accept_states:
            return "The language that accepts no strings (empty language)."
        if set(dfa.accept_states) == set(dfa.states):
            return f"The language of all strings over alphabet {{{', '.join(sorted(dfa.alphabet))}}}."
        if (
            dfa.start_state in dfa.accept_states
            and len(dfa.accept_states) == 1
            and len(dfa.states) == 1
        ):
            return (
                f"The language of all strings over alphabet {{{', '.join(sorted(dfa.alphabet))}}} "
                f"including the empty string."
            )

        return (
            f"A regular language over alphabet {{{', '.join(sorted(dfa.alphabet))}}} "
            f"with {len(dfa.states)} states and {len(dfa.accept_states)} accept state(s)."
        )